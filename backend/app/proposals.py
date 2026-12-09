"""Proposal queue: one pending proposal per (track, Intake source) not yet in a Target."""
from __future__ import annotations

import json
import sqlite3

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


def regenerate(database: Database, user_id: str) -> int:
    """Create proposals for new candidates and refresh pending ones; returns how many were created."""
    created = 0
    with database.session() as db:
        engine = matching.Engine.load(db, user_id)
        if not engine.targets:
            return 0
        existing = {(r["track_id"], r["source_playlist_id"]): r for r in db.execute(
            "SELECT id, track_id, source_playlist_id, status FROM proposals WHERE spotify_user_id=?", (user_id,))}
        candidates = intake_candidates(db, user_id)
        live = {(c["track_id"], c["source_id"]) for c in candidates}
        for key, row in existing.items():  # already in a Target, or the source is no longer an Inbox: nothing to decide
            if row["status"] == "pending" and key not in live:
                db.execute("DELETE FROM proposals WHERE id=?", (row["id"],))
        for cand in candidates:
            key = (cand["track_id"], cand["source_id"])
            row = existing.get(key)
            if row and row["status"] != "pending":
                continue
            ranked = engine.rank(cand["track_id"])
            best = ranked[0] if ranked else None
            stamp = now()
            if not best or best.confidence < MIN_CONFIDENCE:
                if row:
                    db.execute("DELETE FROM proposals WHERE id=?", (row["id"],))
                continue
            reasons = json.dumps(best.reasons, ensure_ascii=False)
            alternatives = json.dumps([{"playlist_id": r.playlist_id, "confidence": r.confidence} for r in ranked[1:4]])
            if row:
                db.execute("""UPDATE proposals SET target_playlist_id=?, confidence=?, match_reasons=?, alternatives=?, updated_at=?
                              WHERE id=?""", (best.playlist_id, best.confidence, reasons, alternatives, stamp, row["id"]))
            else:
                db.execute(
                    """INSERT INTO proposals(spotify_user_id, track_id, source_playlist_id, target_playlist_id, confidence,
                         match_reasons, alternatives, status, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
                    (user_id, cand["track_id"], cand["source_id"], best.playlist_id, best.confidence, reasons, alternatives, stamp, stamp))
                created += 1
    return created
