"""Deciding a proposal (D053). A decision touches the selected (track, source, Target) and nothing else.

The one exception is a gesture that names two pairs: picking another Target from a card approves that pair and closes
the card's own as ``replaced``. The two are linked, so taking the choice back restores both.
"""
from __future__ import annotations

import sqlite3

from . import prefs
from .db import now

UNSET = object()


class DecisionError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _row(db: sqlite3.Connection, user_id: str, proposal_id: int) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM proposals WHERE id=? AND spotify_user_id=?", (proposal_id, user_id)).fetchone()


def decide(db: sqlite3.Connection, user_id: str, proposal_id: int, status: str | None = None,
           target_id: int | None = None, keep_in_source=UNSET) -> int:
    """Apply one decision and return the id of the proposal that now carries it."""
    row = _row(db, user_id, proposal_id)
    if not row:
        raise DecisionError(404, "Proposal not found")
    if row["status"] == "applied":
        raise DecisionError(409, "Proposal already applied on Spotify")
    if target_id is not None and target_id != row["target_playlist_id"]:
        if not db.execute("SELECT 1 FROM playlists WHERE id=? AND spotify_user_id=? AND role='target'",
                          (target_id, user_id)).fetchone():
            raise DecisionError(422, "The destination must be a Target playlist")
        if status != "approved":
            raise DecisionError(422, "Another Target is chosen by approving into it")
    if keep_in_source is not UNSET:
        _keep(db, row, keep_in_source)
        row = _row(db, user_id, proposal_id)
    if status is None:
        return proposal_id
    if status == "approved" and not (target_id or row["target_playlist_id"]):
        raise DecisionError(422, "Pick a Target playlist before approving")
    if row["status"] == "replaced":
        _restore_replacement(db, row)
    if status == "approved" and target_id not in (None, row["target_playlist_id"]):
        return _replace(db, row, target_id)
    _set(db, row, status)
    return proposal_id


def _keep(db: sqlite3.Connection, row: sqlite3.Row, keep: bool | None) -> None:
    source = db.execute("SELECT * FROM playlists WHERE id=?", (row["source_playlist_id"],)).fetchone()
    if keep is False and not prefs.editable_source(source):
        raise DecisionError(422, "Not your playlist: Spotify only lets Stub copy from it")
    db.execute("UPDATE proposals SET keep_in_source=?, updated_at=? WHERE id=?",
               (None if keep is None else int(keep), now(), row["id"]))


def _set(db: sqlite3.Connection, row: sqlite3.Row, status: str) -> None:
    stamp = now()
    db.execute("""UPDATE proposals SET status=?, decided_at=?, updated_at=?, replaced_by=NULL, replaced_was=NULL, apply_note=NULL
                  WHERE id=?""", (status, None if status == "pending" else stamp, stamp, row["id"]))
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


def _replace(db: sqlite3.Connection, row: sqlite3.Row, target_id: int) -> int:
    """Approve the same track and source into another Target, and close this card in its favour."""
    find = "SELECT * FROM proposals WHERE spotify_user_id=? AND track_id=? AND source_playlist_id=? AND target_playlist_id=?"
    pair = (row["spotify_user_id"], row["track_id"], row["source_playlist_id"], target_id)
    other, was = db.execute(find, pair).fetchone(), None
    if other and other["status"] == "applied":
        raise DecisionError(409, "Already applied to that Target on Spotify")
    if other:
        was = other["status"]
    else:  # a Target the engine did not offer: no place among the choices, and no figure unless it is on the card
        fit = db.execute("""SELECT json_extract(value, '$.confidence') FROM json_each(?)
                            WHERE json_extract(value, '$.playlist_id')=?""", (row["alternatives"], target_id)).fetchone()
        db.execute("""INSERT INTO proposals(spotify_user_id, track_id, source_playlist_id, target_playlist_id, confidence,
                        match_reasons, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, '["You picked this Target"]', 'pending', ?, ?)""",
                   (*pair, fit[0] if fit else None, now(), now()))
        other = db.execute(find, pair).fetchone()
    if was != "approved":  # an approval that was already there keeps its own move or copy
        _set(db, other, "approved")
        db.execute("UPDATE proposals SET keep_in_source=? WHERE id=?", (row["keep_in_source"], other["id"]))
    _set(db, row, "replaced")
    db.execute("UPDATE proposals SET replaced_by=?, replaced_was=? WHERE id=?", (other["id"], was, row["id"]))
    return other["id"]


def _restore_replacement(db: sqlite3.Connection, row: sqlite3.Row) -> None:
    """Take back the approval this card was closed for, unless it has been applied, decided again, or was there before."""
    other = _row(db, row["spotify_user_id"], row["replaced_by"]) if row["replaced_by"] else None
    if not other or other["status"] != "approved" or row["replaced_was"] == "approved":
        return
    _set(db, other, row["replaced_was"] or "pending")
    if row["replaced_was"] is None:
        db.execute("DELETE FROM proposals WHERE id=?", (other["id"],))
