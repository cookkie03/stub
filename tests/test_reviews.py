"""D056: reviewing tracks that already sit in a Target."""
from __future__ import annotations

import math

import pytest

from backend.app import proposals, reviews
from tests.conftest import Library
from tests.fakes.spotify import make_track


@pytest.fixture
def targets(logged_in, fake, monkeypatch):
    """'stray' sits in Alpha, but its artist lives in Beta."""
    monkeypatch.setattr(reviews, "MOVE_CONFIDENCE", 1)  # artist evidence alone never calibrates high: the rule is tested apart
    fake.add_playlist("ta", "Alpha", [make_track(f"a{i}", artists=["A"]) for i in range(35)] + [make_track("stray", artists=["B"])])
    fake.add_playlist("tb", "Beta", [make_track(f"b{i}", artists=["B"]) for i in range(35)])
    fake.add_playlist("tc", "Gamma", [make_track(f"c{i}", artists=["C"]) for i in range(35)])
    fake.add_playlist("inbox", "Inbox", [make_track("new", artists=["A"])])
    logged_in.post("/api/sync")
    lib = Library(logged_in, fake)
    look(lib)
    return lib


def look(lib):
    assert lib.client.post("/api/reviews/refresh").status_code == 202
    return lib.client.get("/api/reviews").json()


def queue(lib):
    return [(c["track_id"], lib.names[c["source_playlist_id"]], lib.names[c["target_playlist_id"]]) for c in lib.cards(kind="review")]


def member(database, track, lib, target):
    with database.session() as db:
        row = db.execute("SELECT state, decided_at FROM target_memberships WHERE track_id=? AND target_playlist_id=?",
                         (track, lib.ids[target])).fetchone()
    return row and row["state"]


def age(database, days=800):
    with database.session() as db:
        db.execute("UPDATE proposals SET decided_at=date('now', ?) || 'T00:00:00+00:00' WHERE decided_at IS NOT NULL", (f"-{days} days",))


def test_only_the_track_that_fits_better_elsewhere_is_asked_about(targets, database):
    assert queue(targets) == [("stray", "Alpha", "Beta")]
    state = targets.client.get("/api/reviews").json()
    assert (state["waiting"], state["due"], state["summary"]["home"], state["summary"]["move"]) == (1, False, 105, 1)
    assert member(database, "stray", targets, "Alpha") == "imported"  # being there is not a choice
    card = targets.cards(kind="review")[0]
    assert card["source"]["moves"] is True and card["alternatives"][0]["playlist_id"] == targets.ids["Alpha"]
    assert "stray" not in {c["track_id"] for c in targets.cards()}  # and never mixed with the Inboxes


def test_without_enough_confidence_the_advice_is_to_keep_it(targets, monkeypatch):
    monkeypatch.setattr(reviews, "MOVE_CONFIDENCE", 101)
    look(targets)
    assert queue(targets) == [("stray", "Alpha", "Alpha")]
    assert targets.cards(kind="review")[0]["match_reasons"][0].startswith("Keep it: “Beta” may fit better")


@pytest.mark.parametrize("advice", ["move", "keep"])
def test_keeping_it_is_remembered_writes_nothing_and_ends_the_question(targets, fake, database, monkeypatch, advice):
    if advice == "keep":
        monkeypatch.setattr(reviews, "MOVE_CONFIDENCE", 101)
        look(targets)
    assert targets.patch(targets.cards(kind="review")[0], status="confirmed").status_code == 200
    assert member(database, "stray", targets, "Alpha") == "confirmed"
    assert targets.preview()["total"] == 0
    targets.apply()
    assert "stray" in fake.playlist_track_ids("ta") and "stray" not in fake.playlist_track_ids("tb")
    monkeypatch.setattr(reviews, "MOVE_CONFIDENCE", 1)
    look(targets)
    assert queue(targets) == []
    entry = targets.client.get("/api/decisions", params={"state": "approved"}).json()["decisions"][0]
    assert entry["status"] == "confirmed" and entry["reopen"] and entry["events"][0]["detail"]["kind"] == "review"


def test_a_move_goes_through_the_apply_and_leaves_the_target(targets, fake, database):
    targets.patch(targets.cards(kind="review")[0], status="approved")
    assert "stray" in fake.playlist_track_ids("ta")
    result = targets.apply()
    assert (result["applied"], result["removed_from_source"]) == (1, 1)
    assert "stray" in fake.playlist_track_ids("tb") and "stray" not in fake.playlist_track_ids("ta")
    targets.client.post("/api/sync")
    look(targets)
    assert member(database, "stray", targets, "Beta") == "assigned" and queue(targets) == []
    assert {p["name"]: p["role"] for p in targets.client.get("/api/playlists").json()["playlists"]}["Alpha"] == "target"
    assert len(fake.playlist_track_ids("ta")) == 35


def test_a_copy_can_stay_in_both(targets, fake):
    card = targets.cards(kind="review")[0]
    targets.patch(card, status="approved", keep_in_source=True)
    targets.apply()
    assert "stray" in fake.playlist_track_ids("tb") and "stray" in fake.playlist_track_ids("ta")


def test_picking_another_target_by_hand_is_an_override(targets, fake):
    targets.patch(targets.cards(kind="review")[0], status="approved", target_playlist_id=targets.ids["Gamma"])
    detail = next(e for d in targets.client.get("/api/decisions").json()["decisions"] for e in d["events"] if e["status"] == "approved")["detail"]
    assert detail["instead_of"] == targets.ids["Beta"]
    targets.apply()
    assert "stray" in fake.playlist_track_ids("tc") and "stray" not in fake.playlist_track_ids("ta")


def test_a_rejected_move_is_not_a_confirmation_and_does_not_return(targets, database, fake):
    targets.client.put("/api/preferences/reject", json={"scope": "track", "source": "remove"})
    targets.patch(targets.cards(kind="review")[0], status="rejected")
    look(targets)
    assert queue(targets) == [] and member(database, "stray", targets, "Alpha") == "imported"
    targets.apply()  # the defaults are about Inboxes: a Target loses nothing
    assert "stray" in fake.playlist_track_ids("ta")


def test_undo_brings_the_question_back(targets):
    card = targets.cards(kind="review")[0]
    targets.patch(card, status="confirmed")
    targets.patch(targets.client.get(f"/api/proposals/{card['id']}").json()["proposal"], status="pending", origin="undo")
    assert queue(targets) == [("stray", "Alpha", "Beta")]


def test_an_old_confirmation_may_be_asked_about_again_and_nothing_moves(targets, database, fake):
    targets.patch(targets.cards(kind="review")[0], status="confirmed")
    age(database)
    targets.client.put("/api/preferences/review-after", json={"months": 0})
    look(targets)
    assert queue(targets) == []
    targets.client.put("/api/preferences/review-after", json={"months": 12})
    look(targets)
    assert queue(targets) == [("stray", "Alpha", "Beta")]
    assert targets.cards(kind="review")[0]["match_reasons"][0].startswith("You last decided on it in “Alpha” on ")
    assert member(database, "stray", targets, "Alpha") == "confirmed" and targets.preview()["total"] == 0
    trail = [e["origin"] for d in targets.client.get("/api/decisions").json()["decisions"] for e in d["events"]]
    assert "age" in trail and trail.count("deck") >= 2  # reopened on top of the old decision, not instead of it
    targets.patch(targets.cards(kind="review")[0], status="confirmed")
    look(targets)
    assert queue(targets) == []


def test_crossed_moves_never_lose_the_track(targets, fake, database):
    fake.playlists["tc"].items.append({"track": make_track("stray", artists=["B"]), "item": make_track("stray", artists=["B"]), "added_at": "2026-01-01T00:00:00Z"})
    with database.session() as db:
        uid = db.execute("SELECT spotify_id FROM spotify_users").fetchone()[0]
        for source, target in (("Alpha", "Gamma"), ("Gamma", "Alpha")):
            db.execute("""INSERT INTO proposals(spotify_user_id, track_id, source_playlist_id, target_playlist_id, kind, keep_in_source, status,
                          created_at, updated_at) VALUES (?, 'stray', ?, ?, 'review', 0, 'approved', '2026', '2026')""",
                       (uid, targets.ids[source], targets.ids[target]))
    targets.apply()
    assert "stray" in fake.playlist_track_ids("ta") and "stray" in fake.playlist_track_ids("tc")


def test_a_question_ends_with_the_membership_and_regeneration_leaves_it_alone(targets, database):
    with database.session() as db:
        uid = db.execute("SELECT spotify_id FROM spotify_users").fetchone()[0]
    proposals.regenerate(database, uid)
    assert len(queue(targets)) == 1 and len(targets.cards()) >= 1
    with database.session() as db:
        db.execute("DELETE FROM playlist_items WHERE track_id='stray'")
    proposals.regenerate(database, uid)
    assert queue(targets) == []


def test_an_intake_card_cannot_be_confirmed(targets):
    assert targets.patch(targets.cards()[0], status="confirmed").status_code == 422


# ----- the profile without a member, and copies of a recording (D051) ---------

def test_without_equals_a_profile_built_without_the_track():
    from backend.app.matching import build_profile
    from tests.test_matching import two_targets
    tracks, (groove, _) = two_targets()
    members = [tracks[m] for m in groove.members]
    for i, t in enumerate(members):
        t.year = 2000 + i
    override = {"bpm_min": 100, "bpm_max": 130, "tags": {"house": 0.9}}
    left, built = reviews.without(build_profile(1, "g", members, override), members[0]), build_profile(1, "g", members[1:], override)
    assert left.members == built.members and left.bpm_band == built.bpm_band and left.artists == built.artists
    assert sorted(left.tempos) == pytest.approx(sorted(built.tempos)) and sorted(left.years) == sorted(built.years)
    assert left.tags == pytest.approx(built.tags) and left.centroid == pytest.approx(built.centroid)
    alone = reviews.without(build_profile(1, "g", members[:1], override), members[0])
    assert not len(alone.tempos) and not len(alone.years) and alone.tags == {"house": 0.9} and alone.bpm_band == (100, 115, 130)


def test_a_copy_under_another_id_does_not_vouch_for_the_track_or_make_a_better_place():
    from backend.app.matching import Engine, build_profile
    from tests.test_matching import two_targets
    tracks, (groove, slow) = two_targets()
    tracks["new"].isrc = tracks["h0"].isrc = "SAME"
    members = [[tracks[m] for m in p.members] for p in (groove, slow)]
    engine = Engine(tracks, [build_profile(1, "g", members[0]), build_profile(2, "s", [*members[1], tracks["new"]])])
    assert reviews.advise(engine, "new", {2})[2].kind == "move"       # groove would fit better...
    assert reviews.advise(engine, "new", {1, 2})[2].kind == "home"    # ...but already has the recording
    here = reviews.advise(engine, "h0", {1, 2})[1].here
    assert here.components["artist_lead"] == pytest.approx(math.log2(5))  # four others by the artist, not five


def test_what_the_user_said_of_the_fit_guides_the_review():
    from backend.app.matching import Engine
    from tests.test_matching import two_targets
    tracks, profiles = two_targets()
    ask = lambda track, home, said, margin: reviews.advise(Engine(tracks, profiles, said=said), track, {home}, margin, 0)[home].kind  # noqa: E731
    assert ask("h0", 1, {}, 0) == "home" and ask("h0", 1, {("h0", 1): "no"}, 99) == "move"
    assert ask("h0", 2, {}, 0) == "move" and ask("h0", 2, {("h0", 2): "yes"}, 0) == "home"


@pytest.mark.parametrize("change", [{"role": "archive"}, {"origin": "others"}])
def test_undoing_a_playlist_change_brings_its_open_question_back(targets, change):
    path = f"/api/playlists/{targets.ids['Alpha']}"
    before = next(p for p in targets.client.get("/api/playlists").json()["playlists"] if p["name"] == "Alpha")
    asked = queue(targets)
    assert targets.client.patch(path, json=change).status_code == 200
    assert queue(targets) == []
    undo = {k: before[k] for k in ("role", "role_source", "origin", "origin_source")}
    assert targets.client.patch(path, json=undo).status_code == 200
    assert queue(targets) == asked == [("stray", "Alpha", "Beta")]
