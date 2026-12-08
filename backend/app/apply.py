"""Pipeline 1, push side: write approved proposals to Spotify (append-only)."""
from __future__ import annotations

import sqlite3

from . import spotify_client as spotify
from .db import Database, now


def destination_playlist_id(db: sqlite3.Connection, user: sqlite3.Row, token: str, name: str) -> str:
    existing = db.execute(
        "SELECT spotify_playlist_id FROM spotify_playlists WHERE spotify_user_id=? AND name=? ORDER BY last_seen_sync DESC LIMIT 1",
        (user["spotify_id"], name),
    ).fetchone()
    if existing:
        return existing["spotify_playlist_id"]
    created = spotify.call(f"{spotify.API_BASE}/me/playlists", token=token,
                           json_body={"name": name, "public": False, "description": "Gestita da Spotify Curator"})
    playlist_id = created.get("id")
    if not playlist_id:
        raise spotify.SpotifyError(502, "Spotify non ha restituito la playlist creata")
    db.execute(
        """INSERT INTO spotify_playlists(spotify_user_id, spotify_playlist_id, name, owner_name, snapshot_id, item_total, last_seen_sync)
           VALUES (?, ?, ?, ?, ?, 0, ?)""",
        (user["spotify_id"], playlist_id, created.get("name") or name, user["display_name"], created.get("snapshot_id"), now()),
    )
    return playlist_id


def apply_approved(database: Database, user: sqlite3.Row, token: str) -> dict:
    with database.session() as db:
        rows = db.execute(
            """SELECT * FROM proposals WHERE spotify_user_id=? AND status='approved'
               AND applied_at IS NULL AND spotify_track_id IS NOT NULL AND destination IS NOT NULL""",
            (user["spotify_id"],),
        ).fetchall()
        by_destination: dict[str, list[sqlite3.Row]] = {}
        for row in rows:
            by_destination.setdefault(row["destination"], []).append(row)
        applied = 0
        for destination, candidates in by_destination.items():
            playlist_id = destination_playlist_id(db, user, token, destination)
            uris = [f"spotify:track:{candidate['spotify_track_id']}" for candidate in candidates]
            for start in range(0, len(uris), 100):
                spotify.call(f"{spotify.API_BASE}/playlists/{playlist_id}/items", token=token, json_body={"uris": uris[start:start + 100]})
            db.executemany("UPDATE proposals SET applied_at=? WHERE id=?", [(now(), candidate["id"]) for candidate in candidates])
            applied += len(candidates)
    return {"applied": applied, "mode": "spotify-append", "destinations": len(by_destination)}
