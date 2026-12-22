"""Pipeline 1 push (D016/D017): apply approved proposals safely and idempotently."""
from __future__ import annotations

from tests.fakes.spotify import make_track


def setup_library(fake, inbox_size=3, target_artist="T"):
    fake.add_playlist("tgt", "big target", [make_track(f"t{i}", artists=[target_artist]) for i in range(35)])
    fake.add_playlist("inbox", "Inbox", [make_track(f"in{i}", artists=[target_artist]) for i in range(inbox_size)])


def make_intake(client, name="Inbox"):
    pl = next(p for p in client.get("/api/playlists").json()["playlists"] if p["name"] == name)
    assert client.patch(f"/api/playlists/{pl['id']}", json={"role": "intake"}).status_code == 200


def approve_all(client) -> list[dict]:
    pending = client.get("/api/proposals").json()["proposals"]
    for p in pending:
        assert client.patch(f"/api/proposals/{p['id']}", json={"status": "approved"}).status_code == 200
    return pending


def statuses(client) -> dict[str, str]:
    return {p["track_id"]: (p["status"], p["apply_note"]) for p in client.get("/api/proposals?status=all").json()["proposals"]}


def conflicts(client) -> list[str]:
    return [c["conflict_type"] for c in client.get("/api/conflicts").json()["conflicts"]]


def test_sync_generates_proposals_toward_target(logged_in, fake):
    setup_library(fake)
    logged_in.post("/api/sync")
    proposals = logged_in.get("/api/proposals").json()["proposals"]
    assert {p["track_id"] for p in proposals} == {"in0", "in1", "in2"}
    assert all(p["target_playlist_id"] and p["confidence"] > 0 and p["match_reasons"] for p in proposals)


def test_proposal_disappears_once_the_track_is_in_a_target(logged_in, fake):
    """A track added to a Target outside Curator leaves nothing to decide: its stale proposal must go."""
    setup_library(fake)
    logged_in.post("/api/sync")
    fake.remote_add("tgt", make_track("in0", artists=["T"]))
    logged_in.post("/api/sync")
    assert {p["track_id"] for p in logged_in.get("/api/proposals").json()["proposals"]} == {"in1", "in2"}


def test_proposals_sort_and_filter_server_side(logged_in, fake):
    setup_library(fake, inbox_size=5)
    logged_in.post("/api/sync")
    by_title = logged_in.get("/api/proposals?sort=title&dir=desc").json()
    assert by_title["total"] == 5 and [p["track_id"] for p in by_title["proposals"]][0] == "in4"
    assert logged_in.get("/api/proposals?q=in3").json()["total"] == 1
    assert logged_in.get("/api/proposals?min_confidence=101").status_code == 422
    target = by_title["proposals"][0]["target_playlist_id"]
    assert logged_in.get(f"/api/proposals?target={target}").json()["total"] == 5
    asc = [t["title"] for t in logged_in.get("/api/tracks?sort=title&dir=asc&limit=5").json()["tracks"]]
    desc = [t["title"] for t in logged_in.get("/api/tracks?sort=title&dir=desc&limit=5").json()["tracks"]]
    assert asc == sorted(asc, key=str.lower) and desc == sorted(desc, key=str.lower, reverse=True) and asc != desc


def test_apply_appends_and_is_idempotent(logged_in, fake):
    setup_library(fake)
    logged_in.post("/api/sync")
    approve_all(logged_in)
    preview = logged_in.get("/api/proposals/apply/preview").json()
    assert preview["total"] == 3 and preview["groups"][0]["target"] == "big target"
    result = logged_in.post("/api/proposals/apply").json()
    assert result["applied"] == 3 and result["skipped"] == 0
    assert fake.playlist_track_ids("tgt")[-3:] == ["in0", "in1", "in2"]
    assert fake.playlist_track_ids("inbox") == []  # D041: an owned Inbox moves by default
    writes = len(fake.writes)
    again = logged_in.post("/api/proposals/apply").json()
    assert again["applied"] == 0 and len(fake.writes) == writes
    assert len(fake.playlist_track_ids("tgt")) == 38


def test_track_already_in_target_is_skipped(logged_in, fake):
    setup_library(fake)
    logged_in.post("/api/sync")
    approve_all(logged_in)
    fake.remote_add("tgt", make_track("in1"))  # user added it from the phone meanwhile
    result = logged_in.post("/api/proposals/apply").json()
    assert result["applied"] == 2 and result["skipped"] == 1
    assert fake.playlist_track_ids("tgt").count("in1") == 1
    assert statuses(logged_in)["in1"] == ("skipped", "ALREADY_IN_TARGET")
    assert "SNAPSHOT_CHANGED" in conflicts(logged_in)


def test_track_removed_from_source_is_skipped(logged_in, fake):
    setup_library(fake)
    logged_in.post("/api/sync")
    approve_all(logged_in)
    fake.remote_remove("inbox", "in0")
    result = logged_in.post("/api/proposals/apply").json()
    assert result["applied"] == 2
    assert "in0" not in fake.playlist_track_ids("tgt")
    assert statuses(logged_in)["in0"] == ("skipped", "REMOVED_FROM_SOURCE")


def test_snapshot_changed_midway_rereads_and_dedupes(logged_in, fake):
    setup_library(fake, inbox_size=150)
    logged_in.post("/api/sync")
    make_intake(logged_in)
    approve_all(logged_in)

    def sneak(method, path, uris):  # after batch 1 the user adds a batch-2 track from the app
        if fake.after_write and len(uris) == 100:
            fake.after_write = None
            fake.remote_add("tgt", make_track("in120"))
    fake.after_write = sneak
    result = logged_in.post("/api/proposals/apply").json()
    ids = fake.playlist_track_ids("tgt")
    assert result["applied"] == 149 and ids.count("in120") == 1
    assert len(ids) == 35 + 150
    assert "SNAPSHOT_CHANGED" in conflicts(logged_in)


def test_429_midway_resumes_without_duplicates(logged_in, fake):
    setup_library(fake, inbox_size=150)
    logged_in.post("/api/sync")
    make_intake(logged_in)
    approve_all(logged_in)
    fake.fail(429, "/playlists/tgt/items", method="POST", retry_after=3600, after=1)
    assert logged_in.post("/api/proposals/apply").status_code == 429
    assert len(fake.playlist_track_ids("tgt")) == 135  # first batch landed
    applied_now = [s for s, _ in statuses(logged_in).values() if s == "applied"]
    assert len(applied_now) == 100
    fake.faults.clear()
    result = logged_in.post("/api/proposals/apply").json()
    assert result["applied"] == 50
    ids = fake.playlist_track_ids("tgt")
    assert len(ids) == 185 and len(set(ids)) == 185


def test_remove_after_move_for_owned_intake(logged_in, fake):
    setup_library(fake)
    logged_in.post("/api/sync")
    inbox = next(p for p in logged_in.get("/api/playlists").json()["playlists"] if p["name"] == "Inbox")
    assert logged_in.patch(f"/api/playlists/{inbox['id']}", json={"remove_after_move": True}).status_code == 200
    approve_all(logged_in)
    result = logged_in.post("/api/proposals/apply").json()
    assert result["removed_from_source"] == 3
    assert fake.playlist_track_ids("inbox") == []


def test_remove_after_move_for_liked_songs_uses_library_delete(logged_in, fake):
    fake.add_playlist("tgt", "big target", [make_track(f"t{i}", artists=["T"]) for i in range(35)])
    fake.add_saved(make_track("liked1", artists=["T"]))
    logged_in.post("/api/sync")
    liked = next(p for p in logged_in.get("/api/playlists").json()["playlists"] if p["kind"] == "liked")
    logged_in.patch(f"/api/playlists/{liked['id']}", json={"remove_after_move": True})
    approve_all(logged_in)
    result = logged_in.post("/api/proposals/apply").json()
    assert result["applied"] == 1 and result["removed_from_source"] == 1
    assert ("DELETE", "/me/library", ["liked1"]) in fake.writes
    assert fake.saved == []


def test_third_party_playlists_are_never_modified(logged_in, fake):
    fake.add_playlist("tgt", "big target", [make_track(f"t{i}", artists=["T"]) for i in range(35)])
    fake.add_playlist("rr", "Release Radar", [make_track("r1", artists=["T"])], owner_id="spotify")
    logged_in.post("/api/sync")
    radar = next(p for p in logged_in.get("/api/playlists").json()["playlists"] if p["name"] == "Release Radar")
    assert logged_in.patch(f"/api/playlists/{radar['id']}", json={"remove_after_move": True}).status_code == 422
    approve_all(logged_in)
    logged_in.post("/api/proposals/apply")
    assert fake.playlist_track_ids("rr") == ["r1"]
    assert not any("/playlists/rr/" in path for _, path, _ in fake.writes)


def test_not_owned_target_is_skipped(logged_in, fake):
    fake.add_playlist("theirs", "Someone's mix", [make_track(f"x{i}", artists=["T"]) for i in range(10)], owner_id="friend")
    fake.add_playlist("inbox", "Inbox", [make_track("in0", artists=["T"])])
    logged_in.post("/api/sync")
    theirs = next(p for p in logged_in.get("/api/playlists").json()["playlists"] if p["name"] == "Someone's mix")
    logged_in.patch(f"/api/playlists/{theirs['id']}", json={"role": "target"})
    approve_all(logged_in)
    result = logged_in.post("/api/proposals/apply").json()
    assert result["applied"] == 0 and result["skipped"] == 1
    assert statuses(logged_in)["in0"] == ("skipped", "NOT_OWNED")
    assert fake.writes == []


def test_rejected_pair_is_not_proposed_again(logged_in, fake):
    setup_library(fake, inbox_size=1)
    logged_in.post("/api/sync")
    pid = logged_in.get("/api/proposals").json()["proposals"][0]["id"]
    logged_in.patch(f"/api/proposals/{pid}", json={"status": "rejected"})
    fake.remote_add("inbox", make_track("in-new", artists=["T"]))
    logged_in.post("/api/sync")
    pending = logged_in.get("/api/proposals").json()["proposals"]
    assert [p["track_id"] for p in pending] == ["in-new"]
    assert statuses(logged_in)["in0"][0] == "rejected"


def test_approve_requires_target_and_applied_is_final(logged_in, fake):
    setup_library(fake, inbox_size=1)
    logged_in.post("/api/sync")
    p = logged_in.get("/api/proposals").json()["proposals"][0]
    inbox = next(x for x in logged_in.get("/api/playlists").json()["playlists"] if x["name"] == "Inbox")
    assert logged_in.patch(f"/api/proposals/{p['id']}", json={"target_playlist_id": inbox["id"]}).status_code == 422
    logged_in.patch(f"/api/proposals/{p['id']}", json={"status": "approved"})
    logged_in.post("/api/proposals/apply")
    assert logged_in.patch(f"/api/proposals/{p['id']}", json={"status": "rejected"}).status_code == 409
    assert logged_in.patch("/api/proposals/999", json={"status": "approved"}).status_code == 404


def test_regenerate_ranks_without_holding_the_write_lock_and_decisions_win(logged_in, fake, database, monkeypatch):
    """The Board's writes must never wait behind the matching engine, and a decision taken mid-run is kept."""
    import sqlite3

    from backend.app import matching, proposals
    setup_library(fake)
    logged_in.post("/api/sync")
    first = logged_in.get("/api/proposals").json()["proposals"][0]
    original = matching.Engine.rank
    seen = []

    def rank(self, track_id, *args, **kwargs):
        if len(seen) == 1:  # a decision arrives mid-run, after the first candidate was ranked
            other = sqlite3.connect(database.path, timeout=0.05)
            other.execute("UPDATE proposals SET status='rejected' WHERE id=?", (first["id"],))
            other.commit()
            other.close()
        seen.append(track_id)
        return original(self, track_id, *args, **kwargs)

    monkeypatch.setattr(matching.Engine, "rank", rank)
    with database.session() as db:  # force every pending row to look stale so the write phase touches it
        db.execute("UPDATE proposals SET confidence=0 WHERE status='pending'")
    proposals.regenerate(database, fake.user_id)
    assert seen
    with database.session() as db:
        assert db.execute("SELECT status FROM proposals WHERE id=?", (first["id"],)).fetchone()[0] == "rejected"
        assert db.execute("SELECT MIN(confidence) FROM proposals WHERE status='pending'").fetchone()[0] > 0


def _two_inboxes(logged_in, fake):
    """'dup' sits in two owned Inboxes; both propose the same Target."""
    shared = make_track("dup", artists=["T"])
    fake.add_playlist("tgt", "big target", [make_track(f"t{i}", artists=["T"]) for i in range(35)])
    fake.add_playlist("inbox", "Inbox", [shared, make_track("solo", artists=["T"])])
    fake.add_playlist("inbox2", "Second inbox", [shared])
    logged_in.post("/api/sync")
    make_intake(logged_in, "Inbox")
    make_intake(logged_in, "Second inbox")


def test_one_card_per_track_and_one_decision_moves_it_out_of_every_inbox(logged_in, fake):
    """D042: a track in two Inboxes shows once, the decision covers both, the apply adds once and empties both."""
    _two_inboxes(logged_in, fake)
    cards = logged_in.get("/api/proposals").json()["proposals"]
    dup = [c for c in cards if c["track_id"] == "dup"]
    assert len(dup) == 1 and {s["name"] for s in dup[0]["sources"]} == {"Inbox", "Second inbox"}
    assert all(s["editable"] and s["moves"] for s in dup[0]["sources"])
    assert logged_in.patch(f"/api/proposals/{dup[0]['id']}", json={"status": "approved"}).status_code == 200
    assert {s for _, (s, _n) in [(k, v) for k, v in statuses(logged_in).items() if k == "dup"]} == {"approved"}
    preview = logged_in.get("/api/proposals/apply/preview").json()
    assert preview["total"] == 1 and preview["groups"][0]["removals"] == 1
    result = logged_in.post("/api/proposals/apply").json()
    assert result["applied"] == 1 and result["skipped"] == 0 and result["removed_from_source"] == 2
    assert fake.playlist_track_ids("tgt").count("dup") == 1
    assert "dup" not in fake.playlist_track_ids("inbox") and fake.playlist_track_ids("inbox2") == []


def test_filtered_inbox_comes_first_in_the_card_sources(logged_in, fake):
    """#20: filtering by an Inbox names that Inbox first, and still lists the others."""
    _two_inboxes(logged_in, fake)
    ids = {p["name"]: p["id"] for p in logged_in.get("/api/playlists").json()["playlists"]}
    for first, other in (("Inbox", "Second inbox"), ("Second inbox", "Inbox")):
        cards = logged_in.get("/api/proposals", params={"source": ids[first]}).json()["proposals"]
        dup = next(c for c in cards if c["track_id"] == "dup")
        assert [s["name"] for s in dup["sources"]] == [first, other]


def test_per_track_copy_keeps_it_in_the_inbox(logged_in, fake):
    _two_inboxes(logged_in, fake)
    solo = next(c for c in logged_in.get("/api/proposals").json()["proposals"] if c["track_id"] == "solo")
    logged_in.patch(f"/api/proposals/{solo['id']}", json={"keep_in_source": True, "status": "approved"})
    item = logged_in.get("/api/proposals/apply/preview").json()["groups"][0]["items"][0]
    assert item["sources"][0]["moves"] is False and item["sources"][0]["keep_in_source"] is True
    logged_in.post("/api/proposals/apply")
    assert "solo" in fake.playlist_track_ids("tgt") and "solo" in fake.playlist_track_ids("inbox")


def test_global_default_copy(logged_in, fake):
    _two_inboxes(logged_in, fake)
    assert logged_in.get("/api/preferences").json() == {"move_by_default": True}
    assert logged_in.put("/api/preferences/apply", json={"move": False}).json()["playlists"] >= 2
    cards = logged_in.get("/api/proposals").json()["proposals"]
    assert not any(s["moves"] for c in cards for s in c["sources"])
    solo = next(c for c in cards if c["track_id"] == "solo")
    logged_in.patch(f"/api/proposals/{solo['id']}", json={"keep_in_source": False, "status": "approved"})  # this one moves
    logged_in.post("/api/proposals/apply")
    assert "solo" not in fake.playlist_track_ids("inbox")


def test_regenerate_soon_collapses_a_burst_into_at_most_two_passes(database, monkeypatch):
    """Role taps in quick succession used to start one ranking each, all fighting for the write lock (503/locked)."""
    import threading
    import time

    from backend.app import proposals

    runs, gate = [], threading.Event()

    def slow(_db, user):
        runs.append(user)
        gate.wait(2)

    monkeypatch.setattr(proposals, "regenerate", slow)
    first = threading.Thread(target=proposals.regenerate_soon, args=(database, "u"))
    first.start()
    while not runs:
        time.sleep(0.01)
    for _ in range(5):  # while the first pass is still ranking
        proposals.regenerate_soon(database, "u")
    gate.set()
    first.join(5)
    assert len(runs) == 2  # the running pass, plus one follow-up that covers every later request


def test_shuffle_draws_a_new_order_keeps_decisions_and_defers_recent_tracks(logged_in, fake):
    """Shuffle (#11): weighted draw over what is still pending; shown tracks go last, none is dropped or revived."""
    setup_library(fake, inbox_size=12)
    logged_in.post("/api/sync")
    base = [p["track_id"] for p in logged_in.get("/api/proposals").json()["proposals"]]
    assert len(base) == 12
    decided = logged_in.get("/api/proposals").json()["proposals"][0]
    assert logged_in.patch(f"/api/proposals/{decided['id']}", json={"status": "rejected"}).status_code == 200

    recent = base[:5]
    orders = [[p["track_id"] for p in logged_in.get(f"/api/proposals?sort=shuffle&recent={','.join(recent)}").json()["proposals"]]
              for _ in range(6)]
    for order in orders:
        assert decided["track_id"] not in order            # a decision is never put back in the queue
        assert sorted(order) == sorted(set(base) - {decided["track_id"]})  # nothing else is lost
        fresh = [t for t in order if t not in recent]
        assert order[:len(fresh)] == fresh                 # recently shown tracks come after every other candidate
    assert len({tuple(o) for o in orders}) > 1             # it is a draw, not the same order each time


def test_playlists_name_their_people_as_spotify_does(logged_in, fake):
    """Settings shows who is behind a playlist by display name: you, Spotify, 'Made for you', other owners, collaborators."""
    fake.people["mati"] = "Mati"
    fake.add_playlist("mine", "Mine", [make_track("m1")])
    fake.add_playlist("shared", "Shared", [make_track("s1"), make_track("s2")], added_by=[fake.user_id, "mati"], days_apart=True)
    fake.add_playlist("theirs", "Theirs", [make_track("t1")], owner_id="friend-1", owner_name="Giulia")
    fake.add_playlist("editorial", "This Is Fisher", [make_track("e1")], owner_id="spotify", owner_name="Spotify")
    fake.add_playlist("mix", "Daily Mix 1", [make_track("d1")], owner_id="spotify", owner_name="Spotify")
    logged_in.post("/api/sync")
    body = logged_in.get("/api/playlists").json()
    by = {p["name"]: p for p in body["playlists"]}
    assert body["user_name"] == "Luca"
    assert by["Mine"]["owner"] == "Luca" and by["Mine"]["authors"] == ["Luca"]
    assert by["Shared"]["authors"] == ["Luca", "Mati"]        # the logged-in user plus the other author, by name
    assert by["Theirs"]["owner"] == "Giulia" and by["Theirs"]["authors"] == ["Giulia"]
    assert by["This Is Fisher"]["owner"] == "Spotify" and not by["This Is Fisher"]["made_for_you"]  # Spotify's own list
    assert by["Daily Mix 1"]["owner"] == "Spotify" and by["Daily Mix 1"]["made_for_you"]            # made for you, by Spotify


def test_playlist_covers_are_stored_from_the_list_and_missing_ones_stay_empty(logged_in, fake):
    """#10: the cover comes with /me/playlists (smallest sharp image); Liked Songs and image-less playlists have none."""
    from backend.app.sync import pick_cover

    assert pick_cover([{"url": "big", "width": 640}, {"url": "mid", "width": 300}, {"url": "tiny", "width": 60}]) == "mid"
    assert pick_cover([{"url": "only"}]) == "only" and pick_cover([]) is None and pick_cover(None) is None
    fake.add_playlist("with", "With cover", [make_track("w1")])
    fake.add_playlist("without", "Without cover", [make_track("n1")])
    fake.no_cover.add("without")
    logged_in.post("/api/sync")
    by = {p["name"]: p for p in logged_in.get("/api/playlists").json()["playlists"]}
    assert by["With cover"]["image_url"] == "https://img.example/pl-with.jpg"
    liked = next(p for p in by.values() if p["kind"] == "liked")
    assert by["Without cover"]["image_url"] is None and liked["image_url"] is None
