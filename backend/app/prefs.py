"""Small settings changed from the UI, kept in ``app_config`` (D040, D042)."""
from __future__ import annotations

import sqlite3

from .db import now

MOVE_BY_DEFAULT = "move_by_default"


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


def editable_source(playlist) -> bool:
    """Spotify lets Stub remove from Liked Songs and from playlists you own; nothing else (D017)."""
    return playlist["kind"] == "liked" or bool(playlist["is_owned"])


def moves(keep_in_source, playlist) -> bool:
    """Effective move for one proposal: the track's override wins, else the Inbox's switch."""
    if not editable_source(playlist):
        return False
    return bool(playlist["remove_after_move"]) if keep_in_source is None else not keep_in_source
