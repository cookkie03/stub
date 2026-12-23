"""D055: what a rejection covers, and what it does to the track in its source."""
from __future__ import annotations

import pytest

from backend.app import apply, proposals
from tests.fakes.spotify import make_track


def reject(library, track="dup", source="Inbox", target="Alpha", **options):
    return library.decide(track, source, target, status="rejected", **options)


def queue(library):
    return {(c["track_id"], library.names[c["source_playlist_id"]]) for c in library.cards()}


@pytest.mark.parametrize("scope", ["proposal", "track"])
@pytest.mark.parametrize("source", ["keep", "remove"])
def test_each_default_is_followed_and_an_override_changes_neither(library, scope, source):
    assert {k: v for k, v in library.client.get("/api/preferences").json().items() if k.startswith("reject")} == {
        "reject_scope": "proposal", "reject_source": "keep"}
    library.client.put("/api/preferences/reject", json={"scope": scope, "source": source})
    reject(library, "solo")
    card = library.card("solo", "Inbox", "Alpha")
    assert (card["reject_scope"], card["removal"]) == (scope, "queued" if source == "remove" else None)
    other_scope, other_source = {"proposal": "track", "track": "proposal"}[scope], {"keep": "remove", "remove": "keep"}[source]
    reject(library, "dup", reject_scope=other_scope, reject_source=other_source)
    card = library.card("dup", "Inbox", "Alpha")
    assert (card["reject_scope"], card["removal"]) == (other_scope, "queued" if other_source == "remove" else None)
    saved = library.client.get("/api/preferences").json()
    assert (saved["reject_scope"], saved["reject_source"]) == (scope, source)


def test_ignoring_a_track_silences_every_source_and_target_until_undone(library, database, fake):
    reject(library, reject_scope="track")
    assert {t for t, _ in queue(library)} == {"solo"}
    fake.add_playlist("inbox3", "Third inbox", [make_track("dup", artists=["T"])])
    library.client.post("/api/sync")
    with database.session() as db:
        uid = db.execute("SELECT spotify_id FROM spotify_users").fetchone()[0]
    proposals.regenerate(database, uid)
    assert {t for t, _ in queue(library)} == {"solo"}  # a new Inbox does not bring it back either
    library.patch(library.card("dup", "Inbox", "Alpha"), status="pending", origin="undo")
    proposals.regenerate(database, uid)
    assert {s for t, s in queue_names(library) if t == "dup"} == {"Inbox", "Second inbox", "Third inbox"}


def queue_names(library):
    names = {p["id"]: p["name"] for p in library.client.get("/api/playlists").json()["playlists"]}
    return {(c["track_id"], names[c["source_playlist_id"]]) for c in library.cards()}


def test_rejecting_one_proposal_leaves_the_others_and_does_not_return(library, database):
    before = library.state()
    reject(library, reject_scope="proposal")
    with database.session() as db:
        uid = db.execute("SELECT spotify_id FROM spotify_users").fetchone()[0]
    proposals.regenerate(database, uid)
    assert library.state() == {**before, ("dup", "Inbox", "Alpha"): "rejected"}


def test_changing_the_scope_after_the_fact_brings_the_others_back(library):
    before = library.state()
    reject(library, reject_scope="track")
    reject(library, reject_scope="proposal")
    assert library.state() == {**before, ("dup", "Inbox", "Alpha"): "rejected"}


def test_an_approval_survives_ignoring_the_track(library):
    library.decide("dup", "Second inbox", "Beta", status="approved")
    reject(library, reject_scope="track")
    assert library.card("dup", "Second inbox", "Beta")["status"] == "approved"


def test_a_removal_waits_for_the_apply_and_adds_nothing(library, fake):
    reject(library, reject_source="remove")
    assert "dup" in fake.playlist_track_ids("inbox")
    preview = library.preview()
    assert preview["total"] == 0 and [(r["title"], r["source"], r["stays"]) for r in preview["rejects"]] == [
        (library.card("dup", "Inbox", "Alpha")["title"], "Inbox", False)]
    assert preview["closing"] == {"tracks": 1, "choices": 2}
    result = library.apply()
    assert (result["applied"], result["removed_from_source"]) == (0, 1)
    assert "dup" not in fake.playlist_track_ids("inbox") and "dup" in fake.playlist_track_ids("inbox2")
    assert all("dup" not in fake.playlist_track_ids(t) for t in ("ta", "tb", "tc"))
    card = library.card("dup", "Inbox", "Alpha")
    assert (card["status"], card["removal"], card["locked"]) == ("rejected", "done", True)
    assert library.patch(card, status="pending").status_code == 409  # Spotify has it: no pretending
    events = library.client.get("/api/decisions").json()["decisions"][0]["events"]
    assert events[0]["origin"] == "apply" and events[0]["detail"]["removal"] == "done"


def test_a_planned_removal_is_cancelled_without_the_rejection(library, fake):
    reject(library, reject_source="remove", reject_scope="track")
    reject(library, reject_source="keep")
    card = library.card("dup", "Inbox", "Alpha")
    assert (card["status"], card["reject_scope"], card["removal"]) == ("rejected", "track", None)
    assert library.preview()["rejects"] == []
    library.apply()
    assert "dup" in fake.playlist_track_ids("inbox")


def test_undo_cancels_a_queued_removal(library, fake):
    reject(library, reject_source="remove")
    library.patch(library.card("dup", "Inbox", "Alpha"), status="pending", origin="undo")
    assert library.preview()["rejects"] == []
    library.apply()
    assert "dup" in fake.playlist_track_ids("inbox")


def test_an_approval_that_keeps_the_track_wins_over_a_removal(library, fake):
    library.decide("dup", "Inbox", "Beta", status="approved", keep_in_source=True)
    reject(library, reject_source="remove")
    assert library.preview()["rejects"][0]["stays"] is True
    library.apply()
    assert "dup" in fake.playlist_track_ids("inbox") and "dup" in fake.playlist_track_ids("tb")


def test_a_track_already_gone_is_settled_quietly(library, fake):
    reject(library, reject_source="remove")
    fake.playlists["inbox"].items.clear()
    result = library.apply()
    assert result["removed_from_source"] == 0 and result["conflicts"] == 0
    assert library.preview()["rejects"] == []


def test_a_removal_asked_for_during_an_apply_waits_for_the_next_one(library, fake, monkeypatch):
    library.decide("dup", "Inbox", "Alpha", status="approved")
    read = apply._read_sources

    def read_then_reject(*args):
        present = read(*args)
        if library.card("solo", "Inbox", "Alpha")["status"] == "pending":
            reject(library, "solo", reject_source="remove")
        return present

    monkeypatch.setattr(apply, "_read_sources", read_then_reject)
    library.apply()
    assert library.card("solo", "Inbox", "Alpha")["removal"] == "queued"
    assert "solo" in fake.playlist_track_ids("inbox")
    library.apply()
    assert library.card("solo", "Inbox", "Alpha")["removal"] == "done"
    assert "solo" not in fake.playlist_track_ids("inbox")


def test_a_source_stub_cannot_edit_refuses_the_removal(logged_in, fake):
    fake.add_playlist("tgt", "big target", [make_track(f"t{i}", artists=["T"]) for i in range(35)])
    fake.add_playlist("theirs", "Release Radar", [make_track("x", artists=["T"])], owner_id="spotify", owner_name="Spotify")
    logged_in.post("/api/sync")
    card = logged_in.get("/api/proposals").json()["proposals"][0]
    refused = logged_in.patch(f"/api/proposals/{card['id']}", json={"status": "rejected", "reject_source": "remove"})
    assert refused.status_code == 422 and "Not your playlist" in refused.json()["detail"]
    logged_in.put("/api/preferences/reject", json={"scope": "proposal", "source": "remove"})
    assert logged_in.patch(f"/api/proposals/{card['id']}", json={"status": "rejected"}).status_code == 200  # the default yields
    assert logged_in.get("/api/proposals/apply/preview").json()["rejects"] == []


def test_a_track_is_proposed_again_even_when_its_rejection_is_gone(library, database):
    reject(library, reject_scope="track")
    with database.session() as db:
        db.execute("DELETE FROM proposals WHERE status='rejected'")
        db.execute("DELETE FROM decisions")
    entry = library.client.get("/api/decisions").json()["decisions"][0]
    assert entry["ignored"] is True and entry["reopen"] is False
    assert library.client.delete("/api/tracks/dup/ignore").status_code == 200
    assert "dup" in {t for t, _ in queue(library)}
