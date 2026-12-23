"""Ignoring a whole track (D055): no proposal from any source to any Target until the user takes it back."""
from __future__ import annotations

import sqlite3

from .db import now


def ignore(db: sqlite3.Connection, user_id: str, track_id: str) -> None:
    """Hide what is still undecided. Rows keep their ids, and decisions already made stay as they are."""
    db.execute("INSERT OR IGNORE INTO track_suppressions(spotify_user_id, track_id, created_at) VALUES (?, ?, ?)",
               (user_id, track_id, now()))
    db.execute("""UPDATE proposals SET status='ignored', revision=revision+1, updated_at=?
                  WHERE spotify_user_id=? AND track_id=? AND status='pending'""", (now(), user_id, track_id))


def resume(db: sqlite3.Connection, user_id: str, track_id: str) -> None:
    db.execute("DELETE FROM track_suppressions WHERE spotify_user_id=? AND track_id=?", (user_id, track_id))
    db.execute("""UPDATE proposals SET status='pending', revision=revision+1, updated_at=?
                  WHERE spotify_user_id=? AND track_id=? AND status='ignored'""", (now(), user_id, track_id))


def follow(db: sqlite3.Connection, user_id: str, track_id: str) -> None:
    """Bring the suppression in line after a rejection of this track changed: it lasts while one of them asks for it."""
    wanted = db.execute("""SELECT 1 FROM proposals WHERE spotify_user_id=? AND track_id=? AND status='rejected'
                           AND reject_scope='track'""", (user_id, track_id)).fetchone()
    (ignore if wanted else resume)(db, user_id, track_id)


def enforce(db: sqlite3.Connection, user_id: str) -> None:
    """Hide proposals a regeneration wrote while their track was being ignored."""
    db.execute("""UPDATE proposals SET status='ignored' WHERE spotify_user_id=? AND status='pending'
                  AND track_id IN (SELECT track_id FROM track_suppressions WHERE spotify_user_id=?)""", (user_id, user_id))
