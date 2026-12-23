"""The decision history (D054): who changed which pair, from what to what. Append-only, enforced by the database."""
from __future__ import annotations

import json
import sqlite3

from .db import now

USER_ORIGINS = ("deck", "history", "undo")


def record(db: sqlite3.Connection, row: sqlite3.Row, status: str, origin: str, **detail) -> None:
    """Log one status change of a proposal and move its revision on. ``row`` is the proposal before the change."""
    db.execute("UPDATE proposals SET revision = revision + 1 WHERE id=?", (row["id"],))
    if row["target_playlist_id"] is None:
        return
    db.execute(
        """INSERT INTO decision_events(spotify_user_id, proposal_id, track_id, source_playlist_id, target_playlist_id, origin,
             previous_status, status, detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (row["spotify_user_id"], row["id"], row["track_id"], row["source_playlist_id"], row["target_playlist_id"], origin,
         row["status"], status, json.dumps({k: v for k, v in detail.items() if v is not None}), now()))


FILTERS = {"all": "e.status != 'replaced'", "approved": "e.status IN ('approved', 'confirmed')", "rejected": "e.status = 'rejected'",
           "applied": "e.status IN ('applied', 'skipped')"}


def history(db: sqlite3.Connection, user_id: str, state: str = "all", q: str = "", source: int | None = None,
            target: int | None = None, before: int | None = None, limit: int = 50) -> dict:
    """One entry per pair, latest change first, each with its whole trail. ``next`` continues from the last entry."""
    where = ["e.spotify_user_id = ?", FILTERS[state],
             """NOT EXISTS (SELECT 1 FROM decision_events n WHERE n.spotify_user_id = e.spotify_user_id AND n.track_id = e.track_id
                AND n.source_playlist_id IS e.source_playlist_id AND n.target_playlist_id = e.target_playlist_id AND n.id > e.id)"""]
    params: list = [user_id]
    if q:
        where.append("(t.title LIKE ? OR t.artists LIKE ?)")
        params += [f"%{q}%"] * 2
    if source is not None:
        where.append("e.source_playlist_id = ?")
        params.append(source)
    if target is not None:
        where.append("e.target_playlist_id = ?")
        params.append(target)
    base = " FROM decision_events e JOIN tracks t ON t.id = e.track_id WHERE " + " AND ".join(where)
    total = db.execute("SELECT COUNT(*)" + base, params).fetchone()[0]
    if before is not None:
        base += " AND e.id < ?"
        params.append(before)
    rows = db.execute(f"""
        SELECT e.*, t.title, t.artists, t.album_artwork_url, p.id AS live_id, p.status AS live_status, p.removal, p.apply_note, p.reject_scope,
               EXISTS (SELECT 1 FROM track_suppressions x WHERE x.spotify_user_id = e.spotify_user_id AND x.track_id = e.track_id) AS ignored,
               s.name AS source_name, s.kind AS source_kind, g.name AS target_name
        FROM (SELECT e.id AS event_id{base} ORDER BY e.id DESC LIMIT ?) page JOIN decision_events e ON e.id = page.event_id
        JOIN tracks t ON t.id = e.track_id
        LEFT JOIN proposals p ON p.spotify_user_id = e.spotify_user_id AND p.track_id = e.track_id
             AND p.source_playlist_id = e.source_playlist_id AND p.target_playlist_id = e.target_playlist_id
        LEFT JOIN playlists s ON s.id = e.source_playlist_id LEFT JOIN playlists g ON g.id = e.target_playlist_id
        ORDER BY e.id DESC""", (*params, limit + 1)).fetchall()
    more, rows = len(rows) > limit, rows[:limit]
    return {"total": total, "next": rows[-1]["id"] if more else None, "decisions": [_entry(db, r) for r in rows]}


def _entry(db: sqlite3.Connection, r: sqlite3.Row) -> dict:
    trail = db.execute(
        """SELECT id, origin, previous_status, status, detail, created_at FROM decision_events
           WHERE spotify_user_id=? AND track_id=? AND source_playlist_id IS ? AND target_playlist_id=? ORDER BY id DESC""",
        (r["spotify_user_id"], r["track_id"], r["source_playlist_id"], r["target_playlist_id"])).fetchall()
    # Undecided again, or never decided under this id: with no proposal behind it there is nothing to reopen.
    reopen = r["live_id"] is not None and not locked(r["live_status"], r["removal"])
    return {"event_id": r["id"], "proposal_id": r["live_id"], "track_id": r["track_id"], "title": r["title"], "artists": r["artists"],
            "album_artwork_url": r["album_artwork_url"], "status": r["status"], "decided_at": r["created_at"], "reopen": reopen,
            "ignored": bool(r["ignored"]), "removal": r["removal"], "reject_scope": r["reject_scope"],
            "apply_note": r["apply_note"], "source": "Liked Songs" if r["source_kind"] == "liked" else r["source_name"],
            "target": r["target_name"], "source_playlist_id": r["source_playlist_id"], "target_playlist_id": r["target_playlist_id"],
            "events": [{**dict(e), "detail": {k: v for k, v in json.loads(e["detail"]).items() if k != "op"}, "by_user": e["origin"] in USER_ORIGINS} for e in trail]}


def locked(status: str, removal: str | None) -> bool:
    """Spotify already has the outcome, so changing it here would only pretend to undo it."""
    return status in ("applied", "skipped") or removal == "done"
