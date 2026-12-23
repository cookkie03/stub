"""D053: proposals and decisions belong to one (track, source, Target) triple."""
from __future__ import annotations

import pytest

from backend.app import proposals
from tests.fakes.spotify import make_track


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


def pairs(track, *sources):
    return {(track, s, t) for s in sources for t in ("Alpha", "Beta", "Gamma")}


def test_n_sources_by_m_targets_makes_distinct_cards_first_choices_first(library):
    assert set(library.state()) == pairs("dup", "Inbox", "Second inbox") | pairs("solo", "Inbox")
    cards = library.cards()
    assert [c["choice"] for c in cards] == [1] * 3 + [2] * 3 + [3] * 3
    for c in cards:  # source, Target and figure are the card's own
        assert c["source"]["playlist_id"] == c["source_playlist_id"]
        assert c["source"]["name"] == library.names[c["source_playlist_id"]]
        assert c["target_playlist_id"] not in [a["playlist_id"] for a in c["alternatives"]]
    first = next(c for c in cards if c["track_id"] == "solo" and c["choice"] == 1)
    second = next(c for c in cards if c["track_id"] == "solo" and c["choice"] == 2)
    assert second["confidence"] < first["confidence"]
    assert next(a["confidence"] for a in first["alternatives"] if a["playlist_id"] == second["target_playlist_id"]) == second["confidence"]


def test_filtering_an_inbox_shows_only_its_own_cards(library):
    cards = library.cards(source=library.ids["Second inbox"])
    assert len(cards) == 3 and {c["source"]["name"] for c in cards} == {"Second inbox"}
    playlists = {p["name"]: p for p in library.client.get("/api/playlists").json()["playlists"]}
    assert (playlists["Inbox"]["pending"], playlists["Inbox"]["pending_cards"]) == (2, 6)  # tracks to sort, cards in the deck


@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_a_decision_and_its_undo_touch_one_pair_only(library, status):
    before = library.state()
    library.decide("dup", "Inbox", "Alpha", status=status)
    assert library.state() == {**before, ("dup", "Inbox", "Alpha"): status}
    def siblings(source):
        return {library.names[s["target_playlist_id"]]: s["status"] for s in library.card("dup", source, "Beta")["siblings"]}
    assert siblings("Inbox") == {"Alpha": status, "Gamma": "pending"}
    assert siblings("Second inbox") == {"Alpha": "pending", "Gamma": "pending"}
    library.decide("dup", "Inbox", "Alpha", status="pending")
    assert library.state() == before


def test_keep_or_move_belongs_to_the_selected_card(library):
    library.decide("dup", "Inbox", "Alpha", keep_in_source=True)
    assert library.card("dup", "Inbox", "Alpha")["source"]["moves"] is False
    others = [c for c in library.cards() if c["id"] != library.card("dup", "Inbox", "Alpha")["id"]]
    assert all(c["source"]["moves"] and c["source"]["keep_in_source"] is None for c in others)


def test_rejections_survive_regeneration_without_spreading(library, database):
    library.decide("dup", "Inbox", "Alpha", status="rejected")
    before = library.state()
    assert proposals.regenerate(database, library.fake.user_id) == 0
    assert library.state() == before
    # Rejecting the first choice does not promote the others or pull in a new one.
    assert [c["choice"] for c in library.cards(source=library.ids["Inbox"], q="dup")] == [2, 3]


def test_a_rejection_made_before_sources_were_recorded_still_holds_everywhere(library, database):
    with database.session() as db:
        db.execute("""INSERT INTO decisions(spotify_user_id, track_id, target_playlist_id, decision, decided_at)
                      VALUES (?, 'dup', ?, 'rejected', '2026-01-01')""", (library.fake.user_id, library.ids["Alpha"]))
    proposals.regenerate(database, library.fake.user_id)
    assert set(library.state("dup")) == {p for p in pairs("dup", "Inbox", "Second inbox") if p[2] != "Alpha"}


def test_changing_the_number_of_choices_keeps_every_decision(library):
    library.decide("dup", "Inbox", "Beta", status="approved")
    library.decide("dup", "Inbox", "Gamma", status="rejected")
    before = library.state()
    assert library.client.put("/api/preferences/choices", json={"choices": 1}).status_code == 200
    kept = library.state()
    assert kept[("dup", "Inbox", "Beta")] == "approved" and kept[("dup", "Inbox", "Gamma")] == "rejected"
    assert {k for k, s in kept.items() if s == "pending"} == {("dup", "Inbox", "Alpha"), ("dup", "Second inbox", "Alpha"), ("solo", "Inbox", "Alpha")}
    library.client.put("/api/preferences/choices", json={"choices": 3})
    assert library.state() == before
    assert library.client.get("/api/preferences").json()["choices_per_track"] == 3
    for bad in (0, 6):
        assert library.client.put("/api/preferences/choices", json={"choices": bad}).status_code == 422


def test_picking_another_target_closes_this_card_and_undo_restores_both(library):
    before = library.state()
    done = library.decide("dup", "Inbox", "Alpha", status="approved", target_playlist_id=library.ids["Beta"], keep_in_source=True)
    assert done["proposal_id"] == library.card("dup", "Inbox", "Beta")["id"]
    assert library.state() == {**before, ("dup", "Inbox", "Alpha"): "replaced", ("dup", "Inbox", "Beta"): "approved"}
    assert library.card("dup", "Inbox", "Beta")["source"]["moves"] is False  # what the card said is what was approved
    library.decide("dup", "Inbox", "Alpha", status="pending")
    assert library.state() == before


def test_picking_a_target_that_was_not_offered(library, database):
    library.client.put("/api/preferences/choices", json={"choices": 1})
    before = library.state()
    library.decide("solo", "Inbox", "Alpha", status="approved", target_playlist_id=library.ids["Gamma"])
    picked = library.card("solo", "Inbox", "Gamma")
    assert picked["status"] == "approved" and picked["choice"] is None
    proposals.regenerate(database, library.fake.user_id)
    assert library.state()[("solo", "Inbox", "Alpha")] == "replaced"  # not offered again
    library.decide("solo", "Inbox", "Alpha", status="pending")
    assert library.state() == before


def test_picking_a_target_already_approved_leaves_that_approval_alone(library):
    library.decide("dup", "Inbox", "Beta", status="approved", keep_in_source=True)
    library.decide("dup", "Inbox", "Alpha", status="approved", target_playlist_id=library.ids["Beta"])
    assert library.card("dup", "Inbox", "Beta")["source"]["keep_in_source"] is True
    library.decide("dup", "Inbox", "Alpha", status="pending")
    assert library.state("dup")[("dup", "Inbox", "Beta")] == "approved"


def test_same_track_into_two_targets_leaves_its_inbox_once_after_both(library):
    library.decide("dup", "Inbox", "Alpha", status="approved")
    library.decide("dup", "Inbox", "Beta", status="approved")
    preview = library.preview()
    assert preview["total"] == 2 and [g["target"] for g in preview["groups"]] == ["Alpha", "Beta"]
    assert preview["closing"] == {"tracks": 1, "choices": 1}  # Gamma was not decided: it closes when the track leaves
    result = library.apply()
    assert (result["applied"], result["skipped"], result["removed_from_source"]) == (2, 0, 1)
    fake = library.fake
    assert "dup" in fake.playlist_track_ids("ta") and "dup" in fake.playlist_track_ids("tb")
    assert "dup" not in fake.playlist_track_ids("inbox") and "dup" in fake.playlist_track_ids("inbox2")
    assert [(m, p) for m, p, _ in fake.writes] == [("POST", "/playlists/ta/items"), ("POST", "/playlists/tb/items"), ("DELETE", "/playlists/inbox/items")]
    state = library.state("dup")
    assert ("dup", "Inbox", "Gamma") not in state and state[("dup", "Second inbox", "Gamma")] == "pending"


def test_liked_songs_feed_two_targets_before_the_unlike(logged_in, fake):
    for key in ("ta", "tb"):
        fake.add_playlist(key, key, [make_track(f"{key}{i}", artists=["T"]) for i in range(35)])
    fake.add_saved(make_track("liked1", artists=["T"]))
    logged_in.post("/api/sync")
    for c in logged_in.get("/api/proposals").json()["proposals"]:
        logged_in.patch(f"/api/proposals/{c['id']}", json={"status": "approved"})
    result = logged_in.post("/api/proposals/apply").json()
    assert (result["applied"], result["skipped"], result["removed_from_source"]) == (2, 0, 1)
    assert fake.saved == []


def test_same_track_from_two_inboxes_is_added_once(library):
    library.decide("dup", "Inbox", "Alpha", status="approved")
    library.decide("dup", "Second inbox", "Alpha", status="approved", keep_in_source=True)
    group = library.preview()["groups"][0]
    assert (group["approvals"], group["tracks"], group["removals"]) == (2, 1, 1)
    result = library.apply()
    assert result["applied"] == 1 and library.fake.playlist_track_ids("ta").count("dup") == 1
    assert "dup" not in library.fake.playlist_track_ids("inbox") and "dup" in library.fake.playlist_track_ids("inbox2")


def test_an_explicit_keep_wins_when_approvals_from_one_inbox_disagree(library):
    library.decide("dup", "Inbox", "Alpha", status="approved", keep_in_source=False)
    library.decide("dup", "Inbox", "Beta", status="approved", keep_in_source=True)
    assert [i["source"]["moves"] for g in library.preview()["groups"] for i in g["items"]] == [False, False]
    assert library.apply()["removed_from_source"] == 0
    assert "dup" in library.fake.playlist_track_ids("inbox")


def test_a_copy_left_in_the_inbox_keeps_its_other_choices_open(library, database):
    library.decide("dup", "Inbox", "Alpha", status="approved", keep_in_source=True)
    library.apply()
    library.client.post("/api/sync")
    state = library.state("dup")
    assert state[("dup", "Inbox", "Alpha")] == "applied"
    assert state[("dup", "Inbox", "Beta")] == state[("dup", "Inbox", "Gamma")] == "pending"
    assert ("dup", "Second inbox", "Alpha") not in state  # it is in Alpha already: nothing to propose there
    library.fake.remote_add("tc", make_track("solo", artists=["T"]))  # sorted by hand: settled
    library.client.post("/api/sync")
    assert library.state("solo") == {}


def test_an_interrupted_apply_finishes_the_removals_next_time(library):
    library.decide("dup", "Inbox", "Alpha", status="approved")
    library.decide("solo", "Inbox", "Beta", status="approved")
    library.fake.fail(429, "/playlists/tb/items", method="POST", retry_after=3600)
    assert library.client.post("/api/proposals/apply").status_code == 429
    assert "dup" in library.fake.playlist_track_ids("inbox")  # landed, but still to be taken out
    assert library.preview()["unfinished_removals"] == 1
    result = library.apply()
    assert (result["applied"], result["removed_from_source"]) == (1, 2)
    assert library.fake.playlist_track_ids("inbox") == [] and library.fake.playlist_track_ids("ta").count("dup") == 1
    assert library.preview()["unfinished_removals"] == 0


def test_a_refused_removal_is_retried_and_a_final_refusal_is_not(library):
    library.decide("dup", "Inbox", "Alpha", status="approved")
    library.fake.fail(500, "/playlists/inbox/items", method="DELETE", times=5)
    result = library.apply()
    assert (result["applied"], result["removed_from_source"], result["removals_waiting"]) == (1, 0, 1)
    library.fake.faults.clear()
    library.fake.fail(403, "/playlists/inbox/items", method="DELETE")
    assert library.apply()["removals_waiting"] == 0
    assert library.preview()["unfinished_removals"] == 0
    kinds = [c["conflict_type"] for c in library.client.get("/api/conflicts").json()["conflicts"]]
    assert kinds.count("REMOTE_ERROR") == 2


def test_a_large_move_is_removed_in_batches(logged_in, fake):
    fake.add_playlist("tgt", "big target", [make_track(f"t{i}", artists=["T"]) for i in range(35)])
    fake.add_playlist("inbox", "Inbox", [make_track(f"in{i}", artists=["T"]) for i in range(130)])
    logged_in.post("/api/sync")
    inbox = next(p for p in logged_in.get("/api/playlists").json()["playlists"] if p["name"] == "Inbox")
    logged_in.patch(f"/api/playlists/{inbox['id']}", json={"role": "intake"})
    for c in logged_in.get("/api/proposals").json()["proposals"]:
        logged_in.patch(f"/api/proposals/{c['id']}", json={"status": "approved"})
    assert logged_in.post("/api/proposals/apply").json()["removed_from_source"] == 130
    assert fake.playlist_track_ids("inbox") == []


def test_a_source_stub_cannot_edit_never_promises_a_move(logged_in, fake):
    fake.add_playlist("tgt", "big target", [make_track(f"t{i}", artists=["T"]) for i in range(35)])
    fake.add_playlist("rr", "Release Radar", [make_track("r1", artists=["T"])], owner_id="spotify")
    logged_in.post("/api/sync")
    c = logged_in.get("/api/proposals").json()["proposals"][0]
    assert c["source"]["editable"] is False and c["source"]["moves"] is False
    assert logged_in.patch(f"/api/proposals/{c['id']}", json={"keep_in_source": False}).status_code == 422
