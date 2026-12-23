"""Doubles (D057): matching, choices, and the audited removal against the fake Spotify."""
from __future__ import annotations

import pytest

from backend.app import doubles
from backend.app.doubles import Track, group_tracks, title_parts
from tests.fakes.spotify import make_track


def track(id, title="Song", artist="artist", isrc="X1", duration=200_000, explicit=0, album="Album"):
    base, versions = title_parts(title)
    return Track(id, title, artist, isrc, base, versions, artist, duration, explicit, album)


# ---------------------------------------------------------------- matching

@pytest.mark.parametrize(("title", "base", "versions"), [
    ("Song", "song", ()),
    ("Song (feat. Someone)", "song", ()),
    ("Song - Original Mix", "song", ()),
    ("Song (Album Version)", "song", ()),
    ("Song (Deluxe Edition)", "song", ()),
    ("Song - Remastered 2011", "song", ("remaster",)),
    ("Song (2009 Remaster)", "song", ("remaster",)),
    ("Song (Live at the Depot)", "song", ("live at the depot",)),
    ("Song (Radio Edit)", "song", ("radio edit",)),
    ("Song - A Remix", "song", ("a remix",)),
])
def test_title_parts(title, base, versions):
    assert title_parts(title) == (base, versions)


def groups_of(*tracks_, doubled=()):
    return group_tracks({t.id: t for t in tracks_}, set(doubled))


def test_same_isrc_same_version_is_one_recording():
    (g,) = groups_of(track("a"), track("b", duration=201_500))
    assert g.level == "recording" and g.track_ids == ["a", "b"]


@pytest.mark.parametrize("other", [
    dict(title="Song (Live)"), dict(title="Song - Remastered 2011"), dict(explicit=1), dict(duration=230_000),
    dict(title="Song (A Remix)"),
])
def test_guard_keeps_other_versions_apart(other):
    found = groups_of(track("a"), track("b", **other))
    assert all(g.level != "recording" for g in found)


def test_two_remixes_by_different_people_never_match():
    found = groups_of(track("a", title="Song (Alice Remix)", isrc="X1"), track("b", title="Song (Bob Remix)", isrc="X2", duration=200_500))
    assert found == []


def test_same_isrc_failed_guard_is_only_a_suggestion():
    (g,) = groups_of(track("a"), track("b", duration=230_000))
    assert g.level == "looks_alike"


def test_same_title_artist_other_isrc_within_two_seconds_looks_alike():
    (g,) = groups_of(track("a", isrc="X1"), track("b", isrc="X2", duration=201_000))
    assert g.level == "looks_alike"
    assert groups_of(track("a", isrc="X1"), track("b", isrc="X2", duration=210_000)) == []


def test_looks_alike_does_not_chain():
    found = groups_of(*[track(f"t{i}", isrc=f"I{i}", duration=200_000 + i * 1_500) for i in range(4)])
    assert all(max(1, len(g.track_ids)) <= 2 for g in found)


def test_a_track_twice_is_a_double_of_its_own():
    (g,) = groups_of(track("a"), doubled={"a"})
    assert g.level == "id"


# ---------------------------------------------------------------- helpers

def build(fake, client, lists: dict[str, list], roles: dict[str, str] | None = None, owner: dict[str, str] | None = None):
    for sid, tracks in lists.items():
        other = (owner or {}).get(sid)
        fake.add_playlist(sid, f"List {sid}", tracks, owner_id=other, owner_name="Noor" if other else None)
    client.post("/api/sync")
    ids = {p["name"]: p["id"] for p in client.get("/api/playlists").json()["playlists"]}
    for sid in lists:
        role = (roles or {}).get(sid, "target")
        assert client.patch(f"/api/playlists/{ids[f'List {sid}']}", json={"role": role}).status_code == 200
    return {sid: ids[f"List {sid}"] for sid in lists}


def song(id, **kw):
    kw.setdefault("name", "Song")
    return make_track(id, **kw)


def groups(client, view="across"):
    out = []
    for s in client.get(f"/api/doubles/sets?view={view}").json()["sets"]:
        out += client.get(f"/api/doubles/sets/{s['key']}?view={view}").json()["groups"]
    return out


def leave(client, group, *copies):
    body = {"group": group["key"], "leave": [{"playlist_id": c["playlist_id"], "track_id": c["track_id"], "occurrence": c["occurrence"]} for c in copies]}
    return client.put("/api/doubles/choices", json=body)


def run(client):
    plan = client.get("/api/doubles/preview").json()
    return client.post("/api/doubles/runs", json={"plan_hash": plan["plan_hash"]})


# ---------------------------------------------------------------- finding and choosing

def test_sets_group_doubles_by_the_playlists_that_share_them(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1"), song("s2", name="Other")], "b": [song("s1"), song("s2", name="Other")], "c": [song("s1")]})
    found = logged_in.get("/api/doubles/sets?view=across").json()["sets"]
    assert sorted(len(s["playlist_ids"]) for s in found) == [2, 3]
    assert {ids["a"], ids["b"]} == {i for s in found if len(s["playlist_ids"]) == 2 for i in s["playlist_ids"]}


def test_inboxes_are_not_looked_at_until_asked(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]}, roles={"b": "intake"})
    assert logged_in.get("/api/doubles/sets?view=across").json()["sets"] == []
    assert logged_in.put("/api/doubles/scope", json={"playlist_id": ids["b"], "mode": "change"}).status_code == 200
    assert len(logged_in.get("/api/doubles/sets?view=across").json()["sets"]) == 1


def test_read_only_playlist_cannot_be_changed(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]}, owner={"b": "noor"})
    assert logged_in.put("/api/doubles/scope", json={"playlist_id": ids["b"], "mode": "change"}).status_code == 422
    (g,) = groups(logged_in)
    other = next(c for c in g["copies"] if c["playlist_id"] == ids["b"])
    assert leave(logged_in, g, other).status_code == 422


def test_the_last_copy_in_a_playlist_you_own_stays(logged_in, fake):
    build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    assert leave(logged_in, g, *g["copies"]).status_code == 422
    assert leave(logged_in, g, g["copies"][0]).status_code == 200
    (g,) = groups(logged_in)
    assert sorted(c["lock"] or "" for c in g["copies"]) == ["", "last"]


def test_protected_playlist_never_loses_a_copy(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    assert logged_in.put("/api/doubles/scope", json={"playlist_id": ids["a"], "mode": "protect"}).status_code == 200
    (g,) = groups(logged_in)
    assert leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["a"])).status_code == 422
    assert leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"])).status_code == 200


def test_keep_all_is_remembered_until_a_playlist_joins(logged_in, fake):
    build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    assert logged_in.put("/api/doubles/kept", json={"group": g["key"]}).status_code == 200
    s = logged_in.get("/api/doubles/sets?view=across").json()
    assert s["totals"] == {"groups": 1, "open": 0}
    fake.add_playlist("c", "List c", [song("s1")])
    logged_in.post("/api/sync")
    pid = next(p["id"] for p in logged_in.get("/api/playlists").json()["playlists"] if p["name"] == "List c")
    logged_in.put("/api/doubles/scope", json={"playlist_id": pid, "mode": "change"})
    assert logged_in.get("/api/doubles/sets?view=across").json()["totals"]["open"] == 1


def rule(client, view, name, **kw):
    key = client.get(f"/api/doubles/sets?view={view}").json()["sets"][0]["key"]
    return client.put("/api/doubles/rule", json={"view": view, "set": key, "rule": name, **kw})


def test_one_rule_for_a_whole_set_skips_what_only_looks_alike(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1"), song("s2", name="Two"), song("s3", name="Three", isrc="Q")],
                                  "b": [song("s1"), song("s2", name="Two"), song("s3b", name="Three", isrc="R", duration_ms=201_000)]})
    assert rule(logged_in, "across", "only", playlist_id=ids["a"]).json() == {"decided": 2, "skipped": 0}
    assert logged_in.get("/api/doubles/sets").json()["pending"] == {"copies": 2, "playlists": 1}
    assert [p["id"] for p in logged_in.get("/api/doubles/preview").json()["playlists"]] == [ids["b"]]
    assert rule(logged_in, "across", "clear").json()["decided"] == 2
    assert logged_in.get("/api/doubles/sets").json()["pending"]["copies"] == 0
    rule(logged_in, "across", "all")
    assert logged_in.get("/api/doubles/sets").json()["totals"] == {"groups": 3, "open": 1}
    assert rule(logged_in, "across", "only").status_code == 422


def test_a_rule_leaves_alone_what_the_filters_hide(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1"), song("s2", name="Two", isrc="R")], "b": [song("s1"), song("s2b", name="Two", isrc="R")]})
    assert logged_in.get("/api/doubles/sets?match=id").json()["totals"]["groups"] == 1
    assert logged_in.get("/api/doubles/sets?copies=3").json()["totals"]["groups"] == 0
    assert rule(logged_in, "across", "only", playlist_id=ids["a"], match="id").json()["decided"] == 1


def test_first_and_last_added_stay_inside_their_playlist(logged_in, fake):
    build(fake, logged_in, {"a": [song("s1"), song("x", name="X"), song("s1b", isrc="ISRCS1")], "b": [song("s1")]})
    rule(logged_in, "inside", "last")
    (g,) = groups(logged_in, "inside")
    assert [(c["track_id"], c["here"], c["leave"]) for c in g["copies"]] == [("s1", True, True), ("s1b", True, False), ("s1", False, False)]
    rule(logged_in, "inside", "first")
    (g,) = groups(logged_in, "inside")
    assert [c["leave"] for c in g["copies"]] == [False, True, False]


def test_other_versions_are_mentioned_but_never_offered(logged_in, fake):
    build(fake, logged_in, {"a": [song("s1"), song("s2", name="Song (Live)")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    assert g["others"] == ["Song (Live)"] and {c["track_id"] for c in g["copies"]} == {"s1"}


def test_preview_writes_nothing_and_a_stale_plan_is_refused(logged_in, fake):
    build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, g["copies"][0])
    before = list(fake.writes)
    plan = logged_in.get("/api/doubles/preview").json()
    assert fake.writes == before and plan["copies"] == 1
    leave(logged_in, g)
    assert logged_in.post("/api/doubles/runs", json={"plan_hash": plan["plan_hash"]}).status_code == 409
    assert fake.writes == before


# ---------------------------------------------------------------- removal

def test_different_ids_of_one_recording_inside_a_playlist(logged_in, fake):
    build(fake, logged_in, {"a": [song("s0", name="First", isrc="I0"), song("s1", isrc="I1"), song("s2", name="Last", isrc="I2"),
                                  song("s1b", isrc="I1")]})
    (g,) = groups(logged_in, "inside")
    assert g["level"] == "recording"
    leave(logged_in, g, g["copies"][0])
    report = run(logged_in).json()
    assert report["status"] == "completed" and report["tally"]["done"] == 1
    assert fake.playlist_track_ids("a") == ["s0", "s2", "s1b"]
    assert fake.delete_bodies[-1]["snapshot_id"].startswith("snap-a-")


def test_identical_copies_keep_the_middle_one_in_its_place(logged_in, fake):
    fake.add_playlist("a", "List a", [song("x"), song("s1"), song("y", name="Y"), song("s1"), song("z", name="Z"), song("s1"), song("w", name="W")])
    logged_in.post("/api/sync")
    pid = next(p["id"] for p in logged_in.get("/api/playlists").json()["playlists"])
    logged_in.patch(f"/api/playlists/{pid}", json={"role": "target"})
    (g,) = [x for x in groups(logged_in, "inside") if x["tracks"][0]["id"] == "s1"]
    outer = [c for c in g["copies"] if c["occurrence"] != 1]
    assert leave(logged_in, g, *outer).status_code == 200
    plan = logged_in.get("/api/doubles/preview").json()
    assert plan["readds"] == 1
    report = run(logged_in).json()
    assert report["status"] == "completed" and report["tally"]["readded"] == 1
    assert fake.playlist_track_ids("a") == ["x", "y", "s1", "z", "w"]


def test_a_local_file_does_not_shift_the_re_add(logged_in, fake):
    fake.add_playlist("a", "List a", [song("s1"), song("y", name="Y"), song("s1"), song("z", name="Z")])
    fake.add_local("a", 0)
    logged_in.post("/api/sync")
    pid = next(p["id"] for p in logged_in.get("/api/playlists").json()["playlists"])
    logged_in.patch(f"/api/playlists/{pid}", json={"role": "target"})
    (g,) = groups(logged_in, "inside")
    first = next(c for c in g["copies"] if c["occurrence"] == 0)
    leave(logged_in, g, first)
    run(logged_in)
    assert fake.playlist_track_ids("a") == [None, "y", "s1", "z"]


def test_across_playlists_and_the_keeper_is_checked(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1"), song("s2", name="Two")], "b": [song("s1"), song("s2", name="Two")]})
    for g in groups(logged_in):
        leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    fake.remote_remove("a", "s2")                       # the keeper of one group disappears after the review
    report = run(logged_in).json()
    assert report["tally"]["done"] == 1 and report["tally"]["skipped"] == 1
    assert {i["reason"] for i in report["items"] if i["status"] == "skipped"} == {"KEEPER_GONE"}
    assert fake.playlist_track_ids("b") == ["s2"] and fake.playlist_track_ids("a") == ["s1"]


def test_an_old_snapshot_does_not_vouch_for_the_keeper(logged_in, fake):
    """Spotify updates a list at once but reports the previous snapshot_id for up to a minute."""
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    fake.playlists["a"].shown_snapshot = fake.playlists["a"].snapshot_id
    fake.remote_remove("a", "s1")
    report = run(logged_in).json()
    assert {i["reason"] for i in report["items"]} == {"KEEPER_GONE"}
    assert fake.playlist_track_ids("b") == ["s1"]


def test_resuming_under_an_old_snapshot_still_adds_the_kept_copy_back(logged_in, fake):
    fake.add_playlist("a", "List a", [song("s1"), song("y", name="Y"), song("s1")])
    logged_in.post("/api/sync")
    pid = next(p["id"] for p in logged_in.get("/api/playlists").json()["playlists"])
    logged_in.patch(f"/api/playlists/{pid}", json={"role": "target"})
    (g,) = groups(logged_in, "inside")
    leave(logged_in, g, next(c for c in g["copies"] if c["occurrence"] == 1))
    fake.playlists["a"].shown_snapshot = fake.playlists["a"].snapshot_id
    fake.fail(503, "/playlists/a/items", method="POST", times=9)
    report = run(logged_in).json()
    assert report["status"] == "paused" and fake.playlist_track_ids("a") == ["y"]
    fake.faults.clear()
    done = logged_in.post(f"/api/doubles/runs/{report['id']}/resume").json()
    assert done["status"] == "completed" and fake.playlist_track_ids("a") == ["s1", "y"]


def test_a_copy_already_removed_is_skipped_and_a_new_one_is_not_touched(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1"), song("s2", name="Two")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    fake.remote_remove("b", "s1")
    fake.remote_add("b", song("s9", name="Nine"))
    report = run(logged_in).json()
    assert {i["reason"] for i in report["items"]} == {"ALREADY_GONE"}
    assert "s9" in fake.playlist_track_ids("b")


def test_a_rate_limit_pauses_and_resume_repeats_nothing(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1"), song("s2", name="Two")], "b": [song("s1"), song("s2", name="Two")]})
    for g in groups(logged_in):
        leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    fake.fail(429, "/playlists/b/items", method="DELETE", retry_after=120)
    report = run(logged_in).json()
    assert report["status"] == "paused" and report["tally"]["done"] == 0 and fake.playlist_track_ids("b") == ["s1", "s2"]
    done = logged_in.post(f"/api/doubles/runs/{report['id']}/resume").json()
    assert done["status"] == "completed" and done["tally"]["done"] == 2 and fake.playlist_track_ids("b") == []
    deletes = [w for w in fake.writes if w[0] == "DELETE" and w[1].endswith("/b/items")]
    assert len(deletes) == 1


def test_a_crash_between_the_removal_and_the_re_add_is_finished_once(logged_in, fake):
    fake.add_playlist("a", "List a", [song("s1"), song("y", name="Y"), song("s1")])
    logged_in.post("/api/sync")
    pid = next(p["id"] for p in logged_in.get("/api/playlists").json()["playlists"])
    logged_in.patch(f"/api/playlists/{pid}", json={"role": "target"})
    (g,) = groups(logged_in, "inside")
    leave(logged_in, g, g["copies"][1])
    fake.fail(429, "/playlists/a/items", method="POST", retry_after=120)
    report = run(logged_in).json()
    assert report["status"] == "paused" and fake.playlist_track_ids("a") == ["y"]
    done = logged_in.post(f"/api/doubles/runs/{report['id']}/resume").json()
    assert done["status"] == "completed" and fake.playlist_track_ids("a") == ["s1", "y"]
    again = logged_in.post(f"/api/doubles/runs/{report['id']}/resume").json()
    assert fake.playlist_track_ids("a") == ["s1", "y"] and again["tally"]["readded"] == 1


def test_one_playlist_failing_does_not_stop_the_others(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")], "c": [song("s1")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, *[c for c in g["copies"] if c["playlist_id"] != ids["a"]])
    fake.fail(403, "/playlists/b/items", method="DELETE")
    report = run(logged_in).json()
    assert report["status"] == "completed" and report["tally"]["failed"] == 1 and report["tally"]["done"] == 1
    assert fake.playlist_track_ids("b") == ["s1"] and fake.playlist_track_ids("c") == []


def test_big_removals_go_in_batches(logged_in, fake):
    many = [song(f"t{i}", name=f"T{i}", isrc=f"I{i}") for i in range(101)]
    ids = build(fake, logged_in, {"a": many, "b": many})
    for g in groups(logged_in):
        leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    report = run(logged_in).json()
    assert report["tally"]["done"] == 101
    assert sorted(len(w[2]) for w in fake.writes if w[0] == "DELETE" and "/b/" in w[1]) == [1, 100]


def test_liked_songs_go_in_batches_of_forty(logged_in, fake):
    many = [song(f"t{i}", name=f"T{i}", isrc=f"I{i}") for i in range(41)]
    for t in many:
        fake.add_saved(t)
    ids = build(fake, logged_in, {"a": many})
    liked = next(p["id"] for p in logged_in.get("/api/playlists").json()["playlists"] if p["kind"] == "liked")
    logged_in.put("/api/doubles/scope", json={"playlist_id": liked, "mode": "change"})
    for g in groups(logged_in):
        leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == liked))
    assert ids["a"]
    report = run(logged_in).json()
    assert report["tally"]["done"] == 41 and fake.saved == []
    assert sorted(len(w[2]) for w in fake.writes if w[1] == "/me/library") == [1, 40]


def test_it_never_overlaps_a_sync_or_a_deck_apply(logged_in, fake, app):
    build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, g["copies"][0])
    plan = logged_in.get("/api/doubles/preview").json()
    lock = app.state.jobs.lock("apply:user-1")
    assert lock.acquire(blocking=False)
    try:
        assert logged_in.post("/api/doubles/runs", json={"plan_hash": plan["plan_hash"]}).status_code == 409
    finally:
        lock.release()
    assert logged_in.post("/api/doubles/runs", json={"plan_hash": plan["plan_hash"]}).status_code == 200


def test_a_track_waiting_in_the_deck_is_held_back(logged_in, fake, database):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    with database.session() as db:
        db.execute("""INSERT INTO proposals(spotify_user_id, track_id, source_playlist_id, target_playlist_id, status, confidence, created_at, updated_at)
                      VALUES ('user-1', 's1', ?, ?, 'approved', 90, 'x', 'x')""", (ids["b"], ids["a"]))
    plan = logged_in.get("/api/doubles/preview").json()
    assert plan["playlists"] == [] and len(plan["held"]) == 1


def propose(database, track_id, source, target, status, **more):
    row = {"spotify_user_id": "user-1", "track_id": track_id, "source_playlist_id": source, "target_playlist_id": target,
           "status": status, "created_at": "x", "updated_at": "x", **more}
    with database.session() as db:
        db.execute(f"INSERT INTO proposals({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))


def test_a_copy_the_deck_is_about_to_remove_is_not_the_one_that_stays(logged_in, fake, database):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    propose(database, "s1", ids["a"], ids["b"], "rejected", removal="queued", kind="review")
    plan = logged_in.get("/api/doubles/preview").json()
    assert plan["playlists"] == [] and len(plan["held"]) == 1


def test_a_deck_decision_made_while_the_run_was_paused_protects_the_last_copy(logged_in, fake, database):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    plan = logged_in.get("/api/doubles/preview").json()
    run = logged_in.post("/api/doubles/runs", json={"plan_hash": plan["plan_hash"]}).json()
    with database.session() as db:  # as if it had stopped before writing
        db.execute("UPDATE double_runs SET status='paused'")
        db.execute("UPDATE double_run_items SET status='planned'")
    fake.playlists["b"].items = list(fake.playlists["a"].items)
    fake.playlists["b"].version += 1
    propose(database, "s1", ids["a"], ids["b"], "rejected", removal="queued", kind="review")
    done = logged_in.post(f"/api/doubles/runs/{run['id']}/resume").json()
    assert [i["reason"] for i in done["items"]] == ["KEEPER_GONE"] and len(fake.playlists["b"].items) == 1


def test_open_cards_from_a_removed_copy_go_and_decisions_stay(logged_in, fake, database):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")], "c": [song("z", name="Z")]})
    with database.session() as db:
        db.execute("DELETE FROM proposals")
    propose(database, "s1", ids["b"], ids["c"], "pending", kind="review")
    propose(database, "s1", ids["b"], ids["b"], "confirmed", kind="review")
    propose(database, "s1", ids["a"], ids["c"], "pending", kind="review")
    (g,) = groups(logged_in)
    leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    plan = logged_in.get("/api/doubles/preview").json()
    assert logged_in.post("/api/doubles/runs", json={"plan_hash": plan["plan_hash"]}).json()["tally"]["done"] == 1
    with database.session() as db:
        left = {(r[0], r[1]) for r in db.execute("SELECT source_playlist_id, status FROM proposals WHERE track_id='s1'")}
    assert left == {(ids["b"], "confirmed"), (ids["a"], "pending")}


# ---------------------------------------------------------------- put back

def test_restore_puts_the_copies_back_once(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1"), song("s2", name="Two")], "b": [song("x", name="X"), song("s1"), song("s2", name="Two")]})
    for g in groups(logged_in):
        leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    report = run(logged_in).json()
    assert fake.playlist_track_ids("b") == ["x"] and report["can_restore"]
    back = logged_in.post(f"/api/doubles/runs/{report['id']}/restore").json()
    assert back["status"] == "completed" and back["tally"]["done"] == 2
    assert fake.playlist_track_ids("b") == ["x", "s1", "s2"]
    assert logged_in.post(f"/api/doubles/runs/{report['id']}/restore").status_code == 409
    assert not logged_in.get(f"/api/doubles/runs/{report['id']}").json()["can_restore"]


def test_restore_skips_what_is_already_back(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    report = run(logged_in).json()
    fake.remote_add("b", song("s1"))
    back = logged_in.post(f"/api/doubles/runs/{report['id']}/restore").json()
    assert back["tally"]["skipped"] == 1 and fake.playlist_track_ids("b") == ["s1"]


def test_doubles_never_touch_decisions_or_proposals(logged_in, fake, database):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    run(logged_in)
    with database.session() as db:
        assert db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM proposals WHERE status='applied'").fetchone()[0] == 0


def test_module_exposes_the_documented_levels():
    assert set(doubles.WHY) == {"id", "recording", "looks_alike"}


def test_after_a_run_the_lists_are_current_without_a_sync(logged_in, fake):
    ids = build(fake, logged_in, {"a": [song("s1")], "b": [song("s1"), song("x", name="X")]})
    (g,) = groups(logged_in)
    leave(logged_in, g, next(c for c in g["copies"] if c["playlist_id"] == ids["b"]))
    report = run(logged_in).json()
    after = logged_in.get("/api/doubles/sets").json()
    assert after["sets"] == [] and after["pending"]["copies"] == 0
    logged_in.post(f"/api/doubles/runs/{report['id']}/restore")
    (g,) = groups(logged_in)
    assert not any(c["leave"] for c in g["copies"])
    logged_in.post("/api/sync")
    assert len(groups(logged_in)) == 1


@pytest.mark.parametrize(("status", "method"), [(503, "DELETE"), (503, "POST"), (403, "POST")])
def test_the_kept_copy_is_never_lost_to_an_outage(logged_in, fake, status, method):
    build(fake, logged_in, {"a": [song("s1"), song("y", name="Y"), song("s1")]})
    (g,) = groups(logged_in, "inside")
    leave(logged_in, g, g["copies"][0])
    fake.fail(status, "/playlists/a/items", method=method, times=5 if status == 503 else 1)
    report = run(logged_in).json()
    assert report["status"] == "paused" and not report["can_restore"]
    assert logged_in.get("/api/doubles/sets").json()["unfinished"] == report["id"]
    assert logged_in.post("/api/doubles/runs", json={"plan_hash": "x"}).status_code == 409
    done = logged_in.post(f"/api/doubles/runs/{report['id']}/resume").json()
    assert done["status"] == "completed" and fake.playlist_track_ids("a") == ["y", "s1"]


def test_a_removal_whose_answer_was_lost_still_puts_the_copy_back(logged_in, fake):
    """Spotify removed both copies but the reply never arrived: resuming finds none, and adds the kept one."""
    build(fake, logged_in, {"a": [song("s1"), song("y", name="Y"), song("s1")]})
    (g,) = groups(logged_in, "inside")
    leave(logged_in, g, g["copies"][0])
    fake.fail(503, "/playlists/a/items", method="DELETE", times=5)
    report = run(logged_in).json()
    fake.remote_remove("a", "s1")
    done = logged_in.post(f"/api/doubles/runs/{report['id']}/resume").json()
    assert done["status"] == "completed" and fake.playlist_track_ids("a") == ["y", "s1"]
