"""D061: a decision the device sends twice lands once, and never over a newer one."""
from __future__ import annotations

import pytest


def events(library):
    return [e for d in library.client.get("/api/decisions").json()["decisions"] for e in d["events"]]


def test_the_same_decision_sent_twice_lands_once(library):
    card = library.card("dup", "Inbox", "Alpha")
    body = {"status": "approved", "revision": card["revision"], "op_id": "op-approve"}
    first, again = library.patch(card, **body), library.patch(card, **body)
    assert first.status_code == again.status_code == 200
    assert first.json() == again.json()
    assert first.json()["moved"][str(card["id"])] == [card["revision"], card["revision"] + 1]
    assert len(events(library)) == 1 and "op" not in events(library)[0]["detail"]


@pytest.mark.parametrize("body", [{"status": "rejected", "reject_scope": "track"}, {"status": "approved", "other": True}])
def test_a_decision_that_moves_several_cards_is_recognised_too(library, body):
    card = library.card("dup", "Inbox", "Alpha")
    if body.pop("other", None):
        body = {**body, "target_playlist_id": next(i for n, i in library.ids.items() if n == "Beta")}
    before = library.state("dup")
    body = {**body, "revision": card["revision"], "op_id": "op-several"}
    first = library.patch(card, **body)
    after = library.state("dup")
    assert first.status_code == 200 and before != after
    assert library.patch(card, **body).json() == first.json()
    assert library.state("dup") == after


def test_after_a_newer_decision_the_repeated_one_changes_nothing_and_moves_nothing(library):
    card = library.card("dup", "Inbox", "Alpha")
    body = {"status": "approved", "revision": card["revision"], "op_id": "op-approve"}
    library.patch(card, **body)
    library.decide("dup", "Inbox", "Alpha", status="rejected")
    again = library.patch(card, **body)
    assert again.status_code == 200 and again.json()["moved"] == {}
    assert library.card("dup", "Inbox", "Alpha")["status"] == "rejected"


def test_a_waiting_decision_follows_only_what_its_own_device_moved(library):
    """The other card was decided elsewhere while this device was away: the answer says where it was, so it is refused."""
    mine, other = library.card("dup", "Inbox", "Alpha"), library.card("dup", "Second inbox", "Alpha")
    library.decide("dup", "Second inbox", "Alpha", status="approved")
    moved = library.patch(mine, status="rejected", reject_scope="track", revision=mine["revision"], op_id="op-reject").json()["moved"]
    was = moved.get(str(other["id"]), [None])[0]
    assert was != other["revision"]
    assert library.patch(other, status="rejected", revision=other["revision"], op_id="op-stale").status_code == 409
