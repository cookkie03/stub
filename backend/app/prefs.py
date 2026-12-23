"""Small settings changed from the UI, kept in ``app_config`` (D040, D042, D053)."""
from __future__ import annotations

import sqlite3

from .db import now

MOVE_BY_DEFAULT = "move_by_default"
CHOICES = "choices_per_track"
DEFAULT_CHOICES = 3
MAX_CHOICES = 5
REVIEW_AFTER = "review_after_months"  # 0: a decision about a Target's track is never looked at again
REJECT_SCOPE = "reject_scope"    # proposal | track
REJECT_SOURCE = "reject_source"  # keep | remove


def get(db: sqlite3.Connection, key: str, default: str) -> str:
    row = db.execute("SELECT value FROM app_config WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def put(db: sqlite3.Connection, key: str, value: str) -> None:
    db.execute("""INSERT INTO app_config(key, value, updated_at) VALUES (?, ?, ?)
                  ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
               (key, value, now()))


def move_by_default(db: sqlite3.Connection) -> bool:
    """Whether an editable Inbox moves its tracks on apply (D041), unless the playlist or the track says otherwise."""
    return get(db, MOVE_BY_DEFAULT, "1") == "1"


def choices_per_track(db: sqlite3.Connection) -> int:
    """How many Targets, best first, each track is proposed for (D053)."""
    return min(MAX_CHOICES, max(1, int(get(db, CHOICES, str(DEFAULT_CHOICES)))))


def review_after_months(db: sqlite3.Connection) -> int:
    return int(get(db, REVIEW_AFTER, "12"))


def reject_defaults(db: sqlite3.Connection) -> dict:
    """What a rejection covers and what happens to the track in its source, unless the rejection itself says (D055)."""
    return {"reject_scope": get(db, REJECT_SCOPE, "proposal"), "reject_source": get(db, REJECT_SOURCE, "keep")}


def editable_source(playlist) -> bool:
    """Spotify lets Stub remove from Liked Songs and from playlists you own; nothing else (D017)."""
    return playlist["kind"] == "liked" or bool(playlist["is_owned"])


def moves(keep_in_source, playlist) -> bool:
    """Whether one proposal, on its own, takes the track out of its source: its override wins, else the Inbox's switch."""
    return leaves([keep_in_source], playlist)


def leaves(overrides: list, playlist) -> bool:
    """Whether a track leaves a source, given the overrides of every proposal that lands it from there.

    There is one copy of the track in the source, so approvals can disagree: an explicit "keep" wins, since it is the
    choice that loses nothing, then an explicit "move", then the Inbox's switch.
    """
    if not editable_source(playlist) or 1 in overrides:
        return False
    return 0 in overrides or bool(playlist["remove_after_move"])
