"""Deciding a proposal (D053). A decision touches the selected (track, source, Target) and nothing else.

The one exception is a gesture that names two pairs: picking another Target from a card approves that pair and closes
the card's own as ``replaced``. The two are linked, so taking the choice back restores both.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from . import decision_events, prefs, suppression
from .db import now

UNSET = object()
LANDED = ("approved", "confirmed")


@dataclass(frozen=True)
class Reject:
    """What one rejection covers (D055). None follows what the rejection already says, then the Settings default."""
    scope: str | None = None   # proposal | track
    source: str | None = None  # keep | remove: removing waits for the apply, like every other write


class DecisionError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _row(db: sqlite3.Connection, user_id: str, proposal_id: int) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM proposals WHERE id=? AND spotify_user_id=?", (proposal_id, user_id)).fetchone()


def decide(db: sqlite3.Connection, user_id: str, proposal_id: int, status: str | None = None,
           target_id: int | None = None, keep_in_source=UNSET, origin: str = "deck", revision: int | None = None,
           reject: Reject = Reject(), op: dict | None = None) -> int:
    """Apply one decision and return the id of the proposal that now carries it.

    ``revision`` is the one the caller was looking at: if the proposal has been decided again since, nothing changes.
    ``op`` is kept with the event, so the same request sent twice is recognised (``replay``).
    """
    row = _row(db, user_id, proposal_id)
    if not row:
        raise DecisionError(404, "Proposal not found")
    if decision_events.locked(row["status"], row["removal"]):
        raise DecisionError(409, "Proposal already applied on Spotify")
    if revision is not None and revision != row["revision"]:
        raise DecisionError(409, "This card was decided somewhere else in the meantime")
    if target_id is not None and target_id != row["target_playlist_id"]:
        if not db.execute("SELECT 1 FROM playlists WHERE id=? AND spotify_user_id=? AND role='target'",
                          (target_id, user_id)).fetchone():
            raise DecisionError(422, "The destination must be a Target playlist")
        if status not in ("approved", "confirmed"):
            raise DecisionError(422, "Another Target is chosen by approving into it")
    if keep_in_source is not UNSET:
        _keep(db, row, keep_in_source)
        row = _row(db, user_id, proposal_id)
    if status is None:
        return proposal_id
    if status == "confirmed":
        target_id = row["source_playlist_id"]
    status = _outcome(row, status, target_id or row["target_playlist_id"])
    if status == "approved" and not (target_id or row["target_playlist_id"]):
        raise DecisionError(422, "Pick a Target playlist before approving")
    if row["status"] == "replaced":
        _restore_replacement(db, row, origin)
    if status in LANDED and target_id not in (None, row["target_playlist_id"]):
        return _replace(db, row, target_id, origin, op)
    if status == "rejected":
        _reject(db, row, reject, origin, op)
        return proposal_id
    _set(db, row, status, origin, op=op)
    if status == "pending" and row["status"] in LANDED:
        return _reopen_replaced(db, row, origin)
    return proposal_id


def revisions(db: sqlite3.Connection, user_id: str, proposal_id: int) -> dict[int, int]:
    """The revision of every card of the proposal's track: one gesture can move several of them."""
    return dict(db.execute("""SELECT w.id, w.revision FROM proposals q JOIN proposals w ON w.spotify_user_id=q.spotify_user_id
                              AND w.track_id=q.track_id WHERE q.id=? AND q.spotify_user_id=?""", (proposal_id, user_id)).fetchall())


def replay(db: sqlite3.Connection, user_id: str, proposal_id: int, op_id: str) -> dict | None:
    """The answer to a decision that already landed, or None (D061). The device never got it, so it asks again.

    ``moved`` lets decisions waiting behind this one follow it. If anything about the track changed after it, they must
    not: ``moved`` stays empty, and the revision check refuses them.
    """
    row = _row(db, user_id, proposal_id)
    if not row:
        return None
    events = db.execute("""SELECT proposal_id, detail FROM decision_events WHERE spotify_user_id=? AND track_id=? ORDER BY id DESC""",
                        (user_id, row["track_id"])).fetchall()
    ops = [(json.loads(e["detail"]).get("op") or {}) for e in events]
    at = next((i for i, op in enumerate(ops) if op.get("id") == op_id), None)
    if at is None:
        return None
    after = revisions(db, user_id, proposal_id)
    was = {int(k): v for k, v in ops[at]["was"].items()}
    moved = {i: [was[i], after[i]] for i in after if i in was and was[i] != after[i]} if at == 0 else {}
    landed = next((e["proposal_id"] for e, op in zip(events, ops, strict=True)
                   if op.get("id") == op_id and e["proposal_id"] != proposal_id), proposal_id)
    return {"ok": True, "proposal_id": landed, "revisions": after, "moved": moved}


def _outcome(row: sqlite3.Row, status: str, target_id: int | None) -> str:
    """Approving a track into the Target it is reviewed in writes nothing: it is a confirmation (D056)."""
    if status not in LANDED:
        return status
    if row["kind"] == "review" and target_id == row["source_playlist_id"]:
        return "confirmed"
    if status == "confirmed":
        raise DecisionError(422, "Only a track already in a Target can be confirmed there")
    return "approved"


def _keep(db: sqlite3.Connection, row: sqlite3.Row, keep: bool | None) -> None:
    source = db.execute("SELECT * FROM playlists WHERE id=?", (row["source_playlist_id"],)).fetchone()
    if keep is False and not prefs.editable_source(source):
        raise DecisionError(422, "Not your playlist: Spotify only lets Stub copy from it")
    db.execute("UPDATE proposals SET keep_in_source=?, updated_at=? WHERE id=?",
               (None if keep is None else int(keep), now(), row["id"]))


def _reject(db: sqlite3.Connection, row: sqlite3.Row, reject: Reject, origin: str, op: dict | None = None) -> None:
    default = prefs.reject_defaults(db)
    if row["kind"] == "review":  # those defaults are about Inboxes: a Target never loses a track by default
        default = {"reject_scope": "proposal", "reject_source": "keep"}
    if row["status"] == "rejected":
        default = {"reject_scope": row["reject_scope"] or "proposal", "reject_source": "remove" if row["removal"] == "queued" else "keep"}
    scope, source = reject.scope or default["reject_scope"], reject.source or default["reject_source"]
    if source == "remove" and not prefs.editable_source(
            db.execute("SELECT * FROM playlists WHERE id=?", (row["source_playlist_id"],)).fetchone()):
        if reject.source:
            raise DecisionError(422, "Not your playlist: Spotify does not let Stub remove tracks from it")
        source = "keep"  # a default cannot promise what this source does not allow
    _set(db, row, "rejected", origin, scope=scope, source=source, op=op)
    db.execute("UPDATE proposals SET reject_scope=?, removal=? WHERE id=?",
               (scope, "queued" if source == "remove" else None, row["id"]))
    suppression.follow(db, row["spotify_user_id"], row["track_id"])


def _set(db: sqlite3.Connection, row: sqlite3.Row, status: str, origin: str, **detail) -> None:
    detail = {**detail, "confidence": row["confidence"], "choice": row["choice"], "kind": "review" if row["kind"] == "review" else None}
    decision_events.record(db, row, status, origin, **detail)
    stamp = now()
    db.execute("""UPDATE proposals SET status=?, decided_at=?, updated_at=?, replaced_by=NULL, replaced_was=NULL, apply_note=NULL,
                  reject_scope=NULL, removal=NULL WHERE id=?""", (status, None if status == "pending" else stamp, stamp, row["id"]))
    if row["reject_scope"] == "track" and status != "rejected":
        suppression.follow(db, row["spotify_user_id"], row["track_id"])
    if status == "confirmed":  # "it belongs here" also answers any move out of here not written yet
        db.execute("""UPDATE proposals SET keep_in_source=1, updated_at=? WHERE spotify_user_id=? AND track_id=?
                      AND source_playlist_id=? AND status='approved'""", (stamp, row["spotify_user_id"], row["track_id"], row["source_playlist_id"]))
    if row["target_playlist_id"] is None:
        return
    pair = (row["spotify_user_id"], row["track_id"], row["target_playlist_id"])
    if status in ("approved", "rejected"):
        db.execute(
            """INSERT INTO decisions(spotify_user_id, track_id, target_playlist_id, source_playlist_id, decision, decided_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(spotify_user_id, track_id, COALESCE(source_playlist_id, 0), target_playlist_id)
               DO UPDATE SET decision=excluded.decision, decided_at=excluded.decided_at""",
            (*pair, row["source_playlist_id"], status, stamp))
    else:
        db.execute("""DELETE FROM decisions WHERE spotify_user_id=? AND track_id=? AND target_playlist_id=?
                      AND source_playlist_id=?""", (*pair, row["source_playlist_id"]))


def _replace(db: sqlite3.Connection, row: sqlite3.Row, target_id: int, origin: str, op: dict | None = None) -> int:
    """Approve the same track and source into another Target, and close this card in its favour."""
    find = "SELECT * FROM proposals WHERE spotify_user_id=? AND track_id=? AND source_playlist_id=? AND target_playlist_id=?"
    pair = (row["spotify_user_id"], row["track_id"], row["source_playlist_id"], target_id)
    other, was = db.execute(find, pair).fetchone(), None
    if other and other["status"] == "applied":
        raise DecisionError(409, "Already applied to that Target on Spotify")
    source_target = row["target_playlist_id"]
    if other:
        was = other["status"]
    else:  # a Target the engine did not offer: no place among the choices, and no figure unless it is on the card
        fit = db.execute("""SELECT json_extract(value, '$.confidence') FROM json_each(?)
                            WHERE json_extract(value, '$.playlist_id')=?""", (row["alternatives"], target_id)).fetchone()
        db.execute("""INSERT INTO proposals(spotify_user_id, track_id, source_playlist_id, target_playlist_id, confidence,
                        match_reasons, kind, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, '["You picked this Target"]', ?, 'pending', ?, ?)""",
                   (*pair, fit[0] if fit else None, row["kind"], now(), now()))
        other = db.execute(find, pair).fetchone()
    outcome = _outcome(row, "approved", target_id)
    if was != "approved":  # an approval that was already there keeps its own move or copy
        _set(db, other, outcome, origin, instead_of=source_target, op=op)
        db.execute("UPDATE proposals SET keep_in_source=? WHERE id=?", (row["keep_in_source"], other["id"]))
    _set(db, row, "replaced", origin, replaced_by=target_id, op=op)
    db.execute("UPDATE proposals SET replaced_by=?, replaced_was=? WHERE id=?", (other["id"], was, row["id"]))
    return other["id"]


def _restore_replacement(db: sqlite3.Connection, row: sqlite3.Row, origin: str) -> None:
    """Take back the approval this card was closed for, unless it has been applied, decided again, or was there before."""
    other = _row(db, row["spotify_user_id"], row["replaced_by"]) if row["replaced_by"] else None
    if not other or other["status"] not in LANDED or row["replaced_was"] in LANDED:
        return
    _set(db, other, row["replaced_was"] or "pending", origin)
    if row["replaced_was"] is None:
        db.execute("DELETE FROM proposals WHERE id=?", (other["id"],))


def _reopen_replaced(db: sqlite3.Connection, row: sqlite3.Row, origin: str) -> int:
    """An approval taken back also reopens the cards it was picked from, or their track would lose them for good."""
    replaced = db.execute("SELECT * FROM proposals WHERE spotify_user_id=? AND status='replaced' AND replaced_by=?",
                          (row["spotify_user_id"], row["id"])).fetchall()
    for card in replaced:
        _set(db, card, "pending", origin)
    if replaced and row["choice"] is None:  # the engine never offered this Target: the original card stands for it again
        db.execute("DELETE FROM proposals WHERE id=?", (row["id"],))
        return replaced[0]["id"]
    return row["id"]
