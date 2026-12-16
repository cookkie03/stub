"""Proposal queue: one pending proposal per (track, Intake source) not yet in a Target."""
from __future__ import annotations

import json
import sqlite3
import threading

from . import matching
from .db import Database, now

MIN_CONFIDENCE = 1


def intake_candidates(db: sqlite3.Connection, user_id: str) -> list[sqlite3.Row]:
    """Tracks sitting in an Intake that are in no Target and have no open/closed proposal for that source."""
    return db.execute(
        """SELECT DISTINCT i.track_id, i.playlist_id AS source_id FROM playlist_items i
           JOIN playlists s ON s.id = i.playlist_id
           WHERE s.spotify_user_id = ? AND s.role = 'intake' AND s.removed_remotely_at IS NULL
             AND NOT EXISTS (SELECT 1 FROM playlist_items ti JOIN playlists t ON t.id = ti.playlist_id
                             WHERE ti.track_id = i.track_id AND t.spotify_user_id = s.spotify_user_id
                               AND t.role = 'target' AND t.removed_remotely_at IS NULL)""",
        (user_id,),
    ).fetchall()


_guard = threading.Lock()
_user_locks: dict[str, threading.Lock] = {}
_queued: set[str] = set()


def regenerate_soon(database: Database, user_id: str) -> None:
    """Fire-and-forget regeneration for request handlers: callers never wait for the ranking.

    Requests that arrive while a run is in progress collapse into one follow-up run, so a burst of edits
    (several role taps) costs at most two passes instead of one pass per tap fighting for the write lock.
    """
    with _guard:
        _queued.add(user_id)
        lock = _user_locks.setdefault(user_id, threading.Lock())
    if not lock.acquire(blocking=False):
        return  # the running pass will see the flag and go again
    try:
        while True:
            with _guard:
                if user_id not in _queued:
                    return
                _queued.discard(user_id)
            regenerate(database, user_id)
    finally:
        lock.release()
        with _guard:  # a request that queued between the last check and the release must not be lost
            again = user_id in _queued
        if again:
            regenerate_soon(database, user_id)


def regenerate(database: Database, user_id: str) -> int:
    """Create proposals for new candidates and refresh pending ones; returns how many were created.

    Ranking takes seconds on a real library, so it runs on a read-only snapshot (WAL: no lock held). Only the rows
    that actually change are then written in one short transaction, which re-checks ``status='pending'`` so a
    decision made in the meantime always wins. The Board's writes never wait behind the matching engine.
    """
    with database.session() as db:  # reads only: no write transaction is opened
        engine = matching.Engine.load(db, user_id)
        if not engine.targets:
            return 0
        existing = {(r["track_id"], r["source_playlist_id"]): r for r in db.execute(
            """SELECT id, track_id, source_playlist_id, status, target_playlist_id, confidence, match_reasons, alternatives
               FROM proposals WHERE spotify_user_id=?""", (user_id,))}
        candidates = intake_candidates(db, user_id)
    live = {(c["track_id"], c["source_id"]) for c in candidates}
    deletes = [row["id"] for key, row in existing.items() if row["status"] == "pending" and key not in live]
    updates, inserts = [], []
    for cand in candidates:
        key = (cand["track_id"], cand["source_id"])
        row = existing.get(key)
        if row and row["status"] != "pending":
            continue
        ranked = engine.rank(cand["track_id"])
        best = ranked[0] if ranked else None
        if not best or best.confidence < MIN_CONFIDENCE:
            if row:
                deletes.append(row["id"])
            continue
        reasons = json.dumps(best.reasons, ensure_ascii=False)
        alternatives = json.dumps([{"playlist_id": r.playlist_id, "confidence": r.confidence} for r in ranked[1:4]])
        values = (best.playlist_id, best.confidence, reasons, alternatives)
        if row:
            if (row["target_playlist_id"], row["confidence"], row["match_reasons"], row["alternatives"]) != values:
                updates.append((*values, row["id"]))
        else:
            inserts.append((cand["track_id"], cand["source_id"], *values))
    stamp = now()
    with database.session() as db:
        db.executemany("DELETE FROM proposals WHERE id=? AND status='pending'", [(i,) for i in deletes])
        db.executemany("""UPDATE proposals SET target_playlist_id=?, confidence=?, match_reasons=?, alternatives=?, updated_at=?
                          WHERE id=? AND status='pending'""", [(*u[:4], stamp, u[4]) for u in updates])
        before = db.total_changes
        db.executemany(
            """INSERT OR IGNORE INTO proposals(spotify_user_id, track_id, source_playlist_id, target_playlist_id, confidence,
                 match_reasons, alternatives, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
            [(user_id, *i, stamp, stamp) for i in inserts])
        return db.total_changes - before
