"""Pipeline 1, pull side: mirror saved tracks and playlists into SQLite (read-only on Spotify)."""
from __future__ import annotations

import sqlite3
import uuid

from . import spotify_client as spotify
from .db import Database, now


def upsert_track(db: sqlite3.Connection, user_id: str, track: dict | None, added_at: str | None, sync_id: str) -> str | None:
    if not track or not track.get("id"):
        return None
    album = track.get("album") or {}
    image = next((entry.get("url") for entry in album.get("images", []) if entry.get("url")), None)
    artists = ", ".join(artist.get("name", "") for artist in track.get("artists", []))
    db.execute(
        """INSERT INTO spotify_tracks(spotify_user_id, spotify_track_id, name, artists, album_name, artwork_url, uri, duration_ms, added_at, last_seen_sync)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(spotify_user_id, spotify_track_id) DO UPDATE SET name=excluded.name, artists=excluded.artists,
             album_name=excluded.album_name, artwork_url=excluded.artwork_url, uri=excluded.uri,
             duration_ms=excluded.duration_ms, added_at=COALESCE(excluded.added_at, spotify_tracks.added_at),
             last_seen_sync=excluded.last_seen_sync""",
        (user_id, track["id"], track.get("name") or "Senza titolo", artists, album.get("name"), image,
         track.get("uri"), track.get("duration_ms"), added_at, sync_id),
    )
    return track["id"]


def add_review_candidate(db: sqlite3.Connection, user_id: str, track: dict, source: str) -> bool:
    """Put each saved track in review exactly once; classification comes later."""
    track_id = track.get("id")
    if not track_id:
        return False
    if db.execute("SELECT 1 FROM proposals WHERE spotify_user_id=? AND spotify_track_id=? LIMIT 1", (user_id, track_id)).fetchone():
        return False
    artists = ", ".join(artist.get("name", "") for artist in track.get("artists", []))
    db.execute(
        """INSERT INTO proposals(title, artist, source, tags, destination, confidence, reason, created_at, spotify_user_id, spotify_track_id)
           VALUES (?, ?, ?, 'da classificare', NULL, 0, 'spotify-sync', ?, ?, ?)""",
        (track.get("name") or "Senza titolo", artists, source, now(), user_id, track_id),
    )
    return True


def run_sync(database: Database, user_id: str, token: str) -> dict:
    sync_id = uuid.uuid4().hex
    stats = {"saved_tracks": 0, "playlists": 0, "playlist_items": 0, "review_candidates": 0}
    with database.session() as db:
        db.execute("INSERT INTO sync_runs(id, spotify_user_id, started_at, status) VALUES (?, ?, ?, 'running')", (sync_id, user_id, now()))
    try:
        with database.session() as db:
            for entry in spotify.pages("/me/tracks", token):
                track = entry.get("item") or entry.get("track")
                if upsert_track(db, user_id, track, entry.get("added_at"), sync_id):
                    stats["saved_tracks"] += 1
                    if add_review_candidate(db, user_id, track or {}, "Libreria Spotify"):
                        stats["review_candidates"] += 1
            for playlist in spotify.pages("/me/playlists", token):
                playlist_id = playlist.get("id")
                if not playlist_id:
                    continue
                snapshot = playlist.get("snapshot_id")
                previous = db.execute(
                    "SELECT snapshot_id FROM spotify_playlists WHERE spotify_user_id = ? AND spotify_playlist_id = ?",
                    (user_id, playlist_id),
                ).fetchone()
                db.execute(
                    """INSERT INTO spotify_playlists(spotify_user_id, spotify_playlist_id, name, owner_name, snapshot_id, item_total, last_seen_sync)
                       VALUES (?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(spotify_user_id, spotify_playlist_id) DO UPDATE SET name=excluded.name,
                         owner_name=excluded.owner_name, snapshot_id=excluded.snapshot_id,
                         item_total=excluded.item_total, last_seen_sync=excluded.last_seen_sync""",
                    (user_id, playlist_id, playlist.get("name") or "Senza nome", (playlist.get("owner") or {}).get("display_name"),
                     snapshot, (playlist.get("items") or {}).get("total", 0), sync_id),
                )
                stats["playlists"] += 1
                if previous and previous["snapshot_id"] == snapshot:
                    continue
                for position, entry in enumerate(spotify.pages(f"/playlists/{playlist_id}/items", token)):
                    track = entry.get("item") or entry.get("track")
                    track_id = upsert_track(db, user_id, track, entry.get("added_at"), sync_id)
                    db.execute(
                        """INSERT INTO spotify_playlist_items(spotify_user_id, spotify_playlist_id, position, spotify_track_id, added_at, last_seen_sync)
                           VALUES (?, ?, ?, ?, ?, ?)
                           ON CONFLICT(spotify_user_id, spotify_playlist_id, position) DO UPDATE SET
                             spotify_track_id=excluded.spotify_track_id, added_at=excluded.added_at, last_seen_sync=excluded.last_seen_sync""",
                        (user_id, playlist_id, position, track_id, entry.get("added_at"), sync_id),
                    )
                    stats["playlist_items"] += 1
            db.execute(
                "UPDATE sync_runs SET completed_at=?, status='completed', saved_tracks=?, playlists=?, playlist_items=? WHERE id=?",
                (now(), stats["saved_tracks"], stats["playlists"], stats["playlist_items"], sync_id),
            )
    except spotify.SpotifyError as error:
        with database.session() as db:
            db.execute("UPDATE sync_runs SET completed_at=?, status='failed', error=? WHERE id=?", (now(), error.detail, sync_id))
        raise
    return {"sync_id": sync_id, **stats}
