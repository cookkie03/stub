"""D054: the decision history is persistent, append-only and safe to correct."""
from __future__ import annotations

import sqlite3

import pytest


def history(library, **params):
    return library.client.get("/api/decisions", params=params).json()


def trail(entry):
    return [(e["origin"], e["previous_status"], e["status"]) for e in reversed(entry["events"])]


def test_every_change_is_kept_in_order_and_the_latest_leads(library):
    card = library.card("dup", "Inbox", "Alpha")
    for status, origin in (("approved", "deck"), ("pending", "undo"), ("rejected", "deck"), ("approved", "history")):
        assert library.patch(card, status=status, origin=origin).status_code == 200
    library.decide("solo", "Inbox", "Alpha", status="rejected")
    page = history(library)
    assert [(e["title"], e["status"]) for e in page["decisions"]][0][1] == "rejected" and page["total"] == 2
    entry = page["decisions"][1]
    assert trail(entry) == [("deck", "pending", "approved"), ("undo", "approved", "pending"),
                            ("deck", "pending", "rejected"), ("history", "rejected", "approved")]
    assert (entry["source"], entry["target"], entry["reopen"]) == ("Inbox", "Alpha", True)
    assert all(e["by_user"] and e["created_at"] for e in entry["events"])
    assert [e["track_id"] for e in history(library, state="rejected")["decisions"]] == ["solo"]


def test_two_inboxes_have_their_own_history(library):
    library.decide("dup", "Inbox", "Alpha", status="approved")
    library.decide("dup", "Second inbox", "Alpha", status="rejected")
    assert {(e["source"], e["status"], len(e["events"])) for e in history(library)["decisions"]} == {
        ("Inbox", "approved", 1), ("Second inbox", "rejected", 1)}


def test_the_log_cannot_be_rewritten(library, database):
    library.decide("dup", "Inbox", "Alpha", status="approved")
    for sql in ("UPDATE decision_events SET status='rejected'", "DELETE FROM decision_events"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"), database.session() as db:
            db.execute(sql)


def test_a_stale_screen_does_not_overwrite_a_newer_decision(library):
    card = library.card("dup", "Inbox", "Alpha")
    first = library.patch(card, status="approved", revision=card["revision"])
    assert first.status_code == 200
    stale = library.patch(card, status="rejected", revision=card["revision"])
    assert stale.status_code == 409 and library.card("dup", "Inbox", "Alpha")["status"] == "approved"
    fresh = first.json()["revisions"][str(card["id"])]
    assert library.patch(card, status="rejected", revision=fresh).status_code == 200


def test_an_applied_decision_is_shown_as_such_and_cannot_be_undone(library):
    card = library.card("dup", "Inbox", "Alpha")
    library.patch(card, status="approved")
    library.apply()
    entry = history(library, state="applied")["decisions"][0]
    assert entry["status"] == "applied" and entry["reopen"] is False
    assert trail(entry)[-1] == ("apply", "approved", "applied") and entry["events"][0]["by_user"] is False
    for status in ("pending", "rejected"):
        assert library.patch(card, status=status, origin="history").status_code == 409
    assert library.client.get(f"/api/proposals/{card['id']}").json()["proposal"]["locked"] is True


def test_putting_back_a_redirected_card_reopens_the_card_it_came_from(library):
    card = library.card("dup", "Inbox", "Alpha")
    picked = library.decide("dup", "Inbox", "Alpha", status="approved", target_playlist_id=library.ids["Beta"])["proposal_id"]
    assert [e["target"] for e in history(library)["decisions"]] == ["Beta"]  # the replaced card is not a second decision
    assert library.client.patch(f"/api/proposals/{picked}", json={"status": "pending", "origin": "history"}).status_code == 200
    assert library.card("dup", "Inbox", "Alpha")["status"] == library.card("dup", "Inbox", "Beta")["status"] == "pending"
    assert library.card("dup", "Inbox", "Alpha")["id"] == card["id"]


def test_history_pages_do_not_skip_or_repeat(library):
    for c in library.cards():
        library.patch(c, status="rejected")
    seen, before = [], None
    while True:
        page = history(library, limit=2, **({"before": before} if before else {}))
        assert page["total"] == 9
        seen += [e["event_id"] for e in page["decisions"]]
        before = page["next"]
        if not before:
            break
    assert len(seen) == len(set(seen)) == 9 and seen == sorted(seen, reverse=True)
    assert history(library, q="nothing like this")["decisions"] == []


def test_history_survives_the_proposal(library, database):
    library.decide("dup", "Inbox", "Alpha", status="rejected")
    with database.session() as db:
        db.execute("DELETE FROM proposals WHERE track_id='dup'")
    entry = history(library)["decisions"][0]
    assert entry["status"] == "rejected" and entry["reopen"] is False and entry["proposal_id"] is None
