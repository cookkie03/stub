"""Pipeline 1, pull side (D016): Spotify -> SQLite, never the other way.

- Playlists: items are re-read only when ``snapshot_id`` changed. Each playlist is
  stored in its own transaction together with its snapshot, so a failure halfway
  leaves every finished playlist consistent and the next run resumes.
- Liked Songs: newest-first pages until a known track appears (``added_at`` cursor);
  a full rescan happens only when Spotify's ``total`` disagrees with the local count
  (i.e. something was removed remotely).
- Playlists missing from ``/me/playlists`` are flagged ``removed_remotely_at``.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from collections.abc import Callable

from .db import Database, now
from .spotify_client import SpotifyClient, SpotifyError

TARGET_MIN_ITEMS = 30
INTAKE_PRIORITY = 10
TARGET_SEED_PRIORITY = 20  # a few members per Target first: profiles need them before any Inbox track can match on audio
TARGET_SEED_SIZE = 25


def upsert_track(db: sqlite3.Connection, track: dict | None) -> tuple[str | None, bool]:
    """Insert/update a track; returns ``(track_id, created)``. Skips local files and episodes."""
    if not track or not track.get("id") or track.get("is_local") or track.get("type", "track") != "track":
        return None, False
    album = track.get("album") or {}
    image = next((entry.get("url") for entry in album.get("images", []) if entry.get("url")), None)
    artists = [{"id": a.get("id"), "name": a.get("name", "")} for a in track.get("artists", [])]
    existed = db.execute("SELECT 1 FROM tracks WHERE id = ?", (track["id"],)).fetchone() is not None
    stamp = now()
    db.execute(
        """INSERT INTO tracks(id, isrc, title, artists, artists_json, album_name, album_artwork_url, release_date,
             duration_ms, explicit, popularity, spotify_uri, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET isrc=COALESCE(excluded.isrc, tracks.isrc), title=excluded.title,
             artists=excluded.artists, artists_json=excluded.artists_json, album_name=excluded.album_name,
             album_artwork_url=excluded.album_artwork_url, release_date=excluded.release_date,
             duration_ms=excluded.duration_ms, explicit=excluded.explicit,
             popularity=COALESCE(excluded.popularity, tracks.popularity), spotify_uri=excluded.spotify_uri,
             updated_at=excluded.updated_at""",
        (track["id"], (track.get("external_ids") or {}).get("isrc"), track.get("name") or "Senza titolo",
         ", ".join(a["name"] for a in artists), json.dumps(artists, ensure_ascii=False), album.get("name"), image,
         album.get("release_date"), track.get("duration_ms"), int(bool(track.get("explicit"))), track.get("popularity"),
         track.get("uri"), stamp, stamp),
    )
    return track["id"], not existed


def auto_role(kind: str, is_owned: bool, item_total: int) -> str:
    if kind == "liked" or not is_owned:
        return "intake"
    return "target" if item_total > TARGET_MIN_ITEMS else "intake"


def _ensure_playlist(db: sqlite3.Connection, user_id: str, spotify_id: str, kind: str, meta: dict, sync_id: str) -> sqlite3.Row:
    stamp = now()
    role = auto_role(kind, bool(meta["is_owned"]), meta["item_total"])
    db.execute(
        """INSERT INTO playlists(spotify_user_id, spotify_id, kind, name, description, owner_id, owner_name, is_owned,
             collaborative, role, item_total, last_seen_sync, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(spotify_user_id, spotify_id) DO UPDATE SET name=excluded.name, description=excluded.description,
             owner_id=excluded.owner_id, owner_name=excluded.owner_name, is_owned=excluded.is_owned,
             collaborative=excluded.collaborative, item_total=excluded.item_total, last_seen_sync=excluded.last_seen_sync,
             removed_remotely_at=NULL, updated_at=excluded.updated_at,
             role=CASE WHEN playlists.role_source='auto' THEN excluded.role ELSE playlists.role END""",
        (user_id, spotify_id, kind, meta["name"], meta.get("description"), meta.get("owner_id"), meta.get("owner_name"),
         int(bool(meta["is_owned"])), int(bool(meta.get("collaborative"))), role, meta["item_total"], sync_id, stamp, stamp),
    )
    return db.execute("SELECT * FROM playlists WHERE spotify_user_id=? AND spotify_id=?", (user_id, spotify_id)).fetchone()


def _replace_items(db: sqlite3.Connection, playlist_id: int, entries: list[tuple[str, str | None]], sync_id: str) -> int:
    before = {r[0] for r in db.execute("SELECT track_id FROM playlist_items WHERE playlist_id=?", (playlist_id,))}
    db.execute("DELETE FROM playlist_items WHERE playlist_id=?", (playlist_id,))
    db.executemany(
        "INSERT INTO playlist_items(playlist_id, position, track_id, added_at, last_seen_sync) VALUES (?, ?, ?, ?, ?)",
        [(playlist_id, pos, track_id, added_at, sync_id) for pos, (track_id, added_at) in enumerate(entries)],
    )
    return len(before - {track_id for track_id, _ in entries})


def _read_entries(db: sqlite3.Connection, pages, stats: dict, stop_at: set[str] | None = None) -> list[tuple[str, str | None]]:
    entries: list[tuple[str, str | None]] = []
    for entry in pages:
        track_id, created = upsert_track(db, entry.get("item") or entry.get("track"))
        if not track_id:
            continue
        if stop_at is not None and track_id in stop_at:
            break
        stats["new_tracks"] += int(created)
        entries.append((track_id, entry.get("added_at")))
    return entries


def sync_liked(database: Database, client: SpotifyClient, user_id: str, sync_id: str, stats: dict) -> None:
    first = client.get("/me/tracks?limit=1&offset=0")
    total = int(first.get("total") or 0)
    with database.session() as db:
        liked = _ensure_playlist(db, user_id, "liked", "liked", {"name": "Brani piaciuti", "owner_id": user_id,
                                 "owner_name": None, "is_owned": True, "item_total": total}, sync_id)
        known = [(r["track_id"], r["added_at"]) for r in db.execute(
            "SELECT track_id, added_at FROM playlist_items WHERE playlist_id=? ORDER BY position", (liked["id"],))]
        fresh = _read_entries(db, client.pages("/me/tracks"), stats, stop_at={t for t, _ in known}) if known else []
        if not known or len(known) + len(fresh) != total:
            fresh = _read_entries(db, client.pages("/me/tracks"), {"new_tracks": 0} if known else stats)
            merged = fresh
        else:
            merged = fresh + known
        stats["removed_items"] += _replace_items(db, liked["id"], merged, sync_id)
        db.execute("UPDATE playlists SET item_total=?, snapshot_id=? WHERE id=?", (len(merged), f"liked-{len(merged)}", liked["id"]))
        stats["saved_tracks"] = len(merged)
        stats["playlist_items"] += len(fresh)


def sync_playlists(database: Database, client: SpotifyClient, user_id: str, sync_id: str, stats: dict) -> None:
    seen: set[str] = set()
    for remote in client.pages("/me/playlists"):
        playlist_id = remote.get("id")
        if not playlist_id:
            continue
        seen.add(playlist_id)
        owner = remote.get("owner") or {}
        meta = {"name": remote.get("name") or "Senza nome", "description": remote.get("description"),
                "owner_id": owner.get("id"), "owner_name": owner.get("display_name"),
                "is_owned": owner.get("id") == user_id, "collaborative": remote.get("collaborative"),
                "item_total": int(((remote.get("items") or remote.get("tracks") or {}).get("total")) or 0)}
        snapshot = remote.get("snapshot_id")
        stats["playlists"] += 1
        with database.session() as db:
            local = _ensure_playlist(db, user_id, playlist_id, "playlist", meta, sync_id)
            if local["snapshot_id"] and local["snapshot_id"] == snapshot:
                continue
        # Read outside the write transaction, then store items + snapshot atomically.
        with database.session() as db:
            entries = _read_entries(db, client.pages(f"/playlists/{playlist_id}/items"), stats)
            stats["removed_items"] += _replace_items(db, local["id"], entries, sync_id)
            db.execute("UPDATE playlists SET snapshot_id=?, item_total=? WHERE id=?", (snapshot, len(entries), local["id"]))
            stats["playlists_changed"] += 1
            stats["playlist_items"] += len(entries)
    with database.session() as db:
        rows = db.execute("SELECT id, spotify_id FROM playlists WHERE spotify_user_id=? AND kind='playlist' AND removed_remotely_at IS NULL",
                          (user_id,)).fetchall()
        for row in rows:
            if row["spotify_id"] not in seen:
                db.execute("UPDATE playlists SET removed_remotely_at=?, snapshot_id=NULL WHERE id=?", (now(), row["id"]))


def enqueue_audio(db: sqlite3.Connection) -> int:
    """Queue every track without an analysis row: a seed of each Target first, then intake tracks, then the rest."""
    stamp = now()
    cursor = db.execute(
        """INSERT INTO audio_analysis_runs(id, track_id, status, priority, created_at, updated_at)
           SELECT lower(hex(randomblob(16))), t.id, 'queued',
                  CASE WHEN EXISTS (SELECT 1 FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id
                                    WHERE i.track_id=t.id AND p.role='intake') THEN ? ELSE 0 END, ?, ?
           FROM tracks t WHERE NOT EXISTS (SELECT 1 FROM audio_analysis_runs r WHERE r.track_id=t.id)""",
        (INTAKE_PRIORITY, stamp, stamp),
    )
    db.execute(
        """UPDATE audio_analysis_runs SET priority=? WHERE status='queued' AND priority<? AND track_id IN (
               SELECT track_id FROM (SELECT i.track_id, ROW_NUMBER() OVER (PARTITION BY i.playlist_id ORDER BY i.position) rn
                                     FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id WHERE p.role='target')
               WHERE rn<=?)""",
        (TARGET_SEED_PRIORITY, TARGET_SEED_PRIORITY, TARGET_SEED_SIZE),
    )
    return cursor.rowcount


RATE_LIMITED_UNTIL: dict[str, float] = {}  # user -> epoch; Spotify's Retry-After can be hours after a full sync


def run_sync(database: Database, client: SpotifyClient, user_id: str, trigger: str = "manual",
             after: Callable[[str], int] | None = None) -> dict:
    wait = RATE_LIMITED_UNTIL.get(user_id, 0) - time.time()
    if wait > 0:  # calling while banned only prolongs the ban: no request, no failed run
        resume = time.strftime("%H:%M", time.localtime(time.time() + wait))
        raise SpotifyError(429, f"Spotify ha chiesto di attendere: prossimo sync dopo le {resume}", wait, 429)
    sync_id = uuid.uuid4().hex
    stats = {"saved_tracks": 0, "playlists": 0, "playlists_changed": 0, "playlist_items": 0,
             "new_tracks": 0, "removed_items": 0, "proposals_created": 0}
    with database.session() as db:
        db.execute("INSERT INTO sync_runs(id, spotify_user_id, trigger, started_at, status) VALUES (?, ?, ?, ?, 'running')",
                   (sync_id, user_id, trigger, now()))
    try:
        sync_liked(database, client, user_id, sync_id, stats)
        sync_playlists(database, client, user_id, sync_id, stats)
        with database.session() as db:
            stats["audio_queued"] = enqueue_audio(db)
        if after:
            stats["proposals_created"] = after(user_id)
    except Exception as error:
        detail = error.detail if isinstance(error, SpotifyError) else f"{type(error).__name__}: {error}"
        if isinstance(error, SpotifyError) and error.upstream == 429 and error.retry_after:
            RATE_LIMITED_UNTIL[user_id] = time.time() + error.retry_after
        with database.session() as db:
            db.execute("UPDATE sync_runs SET completed_at=?, status='failed', error=? WHERE id=?", (now(), detail, sync_id))
        raise
    with database.session() as db:
        db.execute(
            """UPDATE sync_runs SET completed_at=?, status='completed', saved_tracks=?, playlists=?, playlists_changed=?,
                 playlist_items=?, new_tracks=?, removed_items=?, proposals_created=? WHERE id=?""",
            (now(), stats["saved_tracks"], stats["playlists"], stats["playlists_changed"], stats["playlist_items"],
             stats["new_tracks"], stats["removed_items"], stats["proposals_created"], sync_id),
        )
    return {"sync_id": sync_id, **stats}
