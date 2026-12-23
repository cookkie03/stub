"""Proposal queue (D053): one proposal per (track, source, Target), for the likely Targets of each track, N at most."""
from __future__ import annotations

import json
import sqlite3
import threading

from . import matching, prefs, reviews, suppression
from .db import Database, now

MIN_CONFIDENCE = 1
ALTERNATIVES = 3  # other Targets shown on a card


def intake_candidates(db: sqlite3.Connection, user_id: str) -> list[sqlite3.Row]:
    """(track, Inbox) pairs still to sort.

    A track that already sits in a Target is sorted, unless Stub put it there and a copy is still in the Inbox: then
    its other choices are still open.
    """
    return db.execute(
        """SELECT DISTINCT i.track_id, i.playlist_id AS source_id FROM playlist_items i
           JOIN playlists s ON s.id = i.playlist_id
           WHERE s.spotify_user_id = ? AND s.role = 'intake' AND s.removed_remotely_at IS NULL
             AND NOT EXISTS (SELECT 1 FROM playlist_items ti JOIN playlists t ON t.id = ti.playlist_id
                             WHERE ti.track_id = i.track_id AND t.spotify_user_id = s.spotify_user_id
                               AND t.role = 'target' AND t.removed_remotely_at IS NULL
                               AND NOT EXISTS (SELECT 1 FROM proposals a
                                               WHERE a.spotify_user_id = s.spotify_user_id AND a.track_id = i.track_id
                                                 AND a.target_playlist_id = t.id AND a.status = 'applied' AND a.kind = 'intake'))""",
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

    Each track is ranked once and its likely Targets, N at most, are offered from every Inbox it sits in. A decided pair keeps
    its place among the N, so rejecting one never pulls in a longer and longer tail; only a higher N adds choices.
    """
    with database.session() as db:  # reads only: no write transaction is opened
        engine = matching.Engine.load(db, user_id)
        if not engine.targets:
            return 0
        engine.rejected = set()  # a rejection belongs to one source: it is applied to pairs below, not to the ranking
        limit = prefs.choices_per_track(db)
        existing = {(r["track_id"], r["source_playlist_id"], r["target_playlist_id"]): r for r in db.execute(
            """SELECT id, track_id, source_playlist_id, target_playlist_id, status, kind, choice, confidence, match_reasons, alternatives
               FROM proposals WHERE spotify_user_id=?""", (user_id,))}
        rejected = {(r["track_id"], r["source_playlist_id"], r["target_playlist_id"]) for r in db.execute(
            """SELECT track_id, source_playlist_id, target_playlist_id FROM decisions
               WHERE spotify_user_id=? AND decision='rejected'""", (user_id,))}
        members = {(r[0], r[1]) for r in db.execute(
            """SELECT i.track_id, i.playlist_id FROM playlist_items i JOIN playlists p ON p.id = i.playlist_id
               WHERE p.spotify_user_id=? AND p.role='target'""", (user_id,))}
        ignored = {r[0] for r in db.execute("SELECT track_id FROM track_suppressions WHERE spotify_user_id=?", (user_id,))}
        sources: dict[str, list[int]] = {}
        for c in intake_candidates(db, user_id):
            if c["track_id"] not in ignored:
                sources.setdefault(c["track_id"], []).append(c["source_id"])
    live: set[tuple] = set()
    updates, inserts = [], []
    for track_id, inboxes in sources.items():
        for values in _choices(engine, track_id, limit):
            target_id = values[0]
            if (track_id, target_id) in members or (track_id, None, target_id) in rejected:
                continue
            for source_id in inboxes:
                key = (track_id, source_id, target_id)
                row = existing.get(key)
                if key in rejected or (row and row["status"] != "pending"):
                    continue
                live.add(key)
                if not row:
                    inserts.append((track_id, source_id, *values))
                elif (row["choice"], row["confidence"], row["match_reasons"], row["alternatives"]) != values[1:]:
                    updates.append((*values[1:], row["id"]))
    deletes = [row["id"] for key, row in existing.items() if row["status"] == "pending" and row["kind"] == "intake" and key not in live]
    stamp = now()
    with database.session() as db:
        db.executemany("DELETE FROM proposals WHERE id=? AND status='pending'", [(i,) for i in deletes])
        db.executemany("""UPDATE proposals SET choice=?, confidence=?, match_reasons=?, alternatives=?, updated_at=?
                          WHERE id=? AND status='pending'""", [(*u[:4], stamp, u[4]) for u in updates])
        before = db.total_changes
        db.executemany(
            """INSERT OR IGNORE INTO proposals(spotify_user_id, track_id, source_playlist_id, target_playlist_id, choice,
                 confidence, match_reasons, alternatives, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
            [(user_id, *i, stamp, stamp) for i in inserts])
        created = db.total_changes - before
        reviews.drop_departed(db, user_id)
        suppression.enforce(db, user_id)
        return created


def _choices(engine: matching.Engine, track_id: str, limit: int) -> list[tuple]:
    """``(target, choice, confidence, reasons, alternatives)`` for the Targets a track is proposed for, at most ``limit``.

    The first choice is always offered, or the track would silently never be sorted. The others have to be likely enough on
    their own (``Engine.admitted``, D051), so a track often gets fewer cards than the setting allows.
    """
    ranked = engine.rank(track_id)
    if not ranked or ranked[0].confidence < MIN_CONFIDENCE:
        return []
    chosen = [ranked[0], *(r for r in engine.admitted(ranked) if r is not ranked[0])][:limit]
    out = []
    for place, best in enumerate(chosen, 1):
        others = [r for r in ranked[:ALTERNATIVES + 1] if r is not best][:ALTERNATIVES]
        out.append((best.playlist_id, place, best.confidence, json.dumps(best.reasons, ensure_ascii=False),
                    json.dumps([{"playlist_id": r.playlist_id, "confidence": r.confidence} for r in others])))
    return out
