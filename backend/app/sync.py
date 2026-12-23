"""Pipeline 1, pull side (D016): Spotify -> SQLite, never the other way.

- Playlists: items are re-read only when ``snapshot_id`` changed. Each playlist is
  stored in its own transaction together with its snapshot, so a failure halfway
  leaves every finished playlist consistent and the next run resumes.
- Liked Songs: newest-first pages until a known track appears (``added_at`` cursor);
  a full rescan happens only when Spotify's ``total`` disagrees with the local count
  (i.e. something was removed remotely).
- Playlists missing from ``/me/playlists`` are flagged ``removed_remotely_at``.
- Origin (D034): Spotify no longer lists the playlists it owns, so "made for you" ones
  arrive as copies the user owns. They are recognised by name pattern plus all items
  added on one day; ``contributors`` counts distinct ``added_by`` users.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from collections.abc import Callable
from urllib.parse import quote

from . import catalog, prefs
from .db import Database, now
from .spotify_client import SpotifyClient, SpotifyError

TARGET_MIN_ITEMS = 30
INTAKE_PRIORITY = 10
TARGET_SEED_PRIORITY = 20  # a few members per Target first: profiles need them before any Inbox track can match on audio
TARGET_SEED_SIZE = 25
TARGET_MEMBER_PRIORITY = 15  # every Target track before Inbox ones: profiles and the matching gate need them (D035)
CONTRIBUTOR_BACKFILL = 10  # playlists re-read per sync to learn added_by, so the backfill never bursts into a 429

# Personalised playlists Spotify generates (English and Italian names). A copy saved under the user's account
# keeps the name and gets every item in one go, which is what tells it apart from a playlist built by hand.
MADE_FOR_YOU = re.compile(
    r"^(daily mix \d+|discover weekly|scopri ogni settimana|release radar|radar delle novit[aà]|on repeat|in repeat|"
    r"repeat rewind|time capsule|capsula del tempo|daylist|your top songs \d{4}|i tuoi brani preferiti( del)? \d{4}|"
    r"this is .+|.+ radio|.+ mix|mix .+|blend|[^()]+ \+ [^()]+|my playlist in a bottle( \d{4})?|la mia playlist futuristica( \d{4})?|"
    r"brani piaciuti mix|discover weekly archive)$",
    re.IGNORECASE,
)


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
             duration_ms, explicit, popularity, spotify_uri, created_at, updated_at, album_id, album_type)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET isrc=COALESCE(excluded.isrc, tracks.isrc), title=excluded.title,
             artists=excluded.artists, artists_json=excluded.artists_json, album_name=excluded.album_name,
             album_artwork_url=excluded.album_artwork_url, release_date=excluded.release_date,
             duration_ms=excluded.duration_ms, explicit=excluded.explicit,
             popularity=COALESCE(excluded.popularity, tracks.popularity), spotify_uri=excluded.spotify_uri,
             album_id=COALESCE(excluded.album_id, tracks.album_id), album_type=COALESCE(excluded.album_type, tracks.album_type),
             updated_at=excluded.updated_at""",
        (track["id"], (track.get("external_ids") or {}).get("isrc"), track.get("name") or "Senza titolo",
         ", ".join(a["name"] for a in artists), json.dumps(artists, ensure_ascii=False), album.get("name"), image,
         album.get("release_date"), track.get("duration_ms"), int(bool(track.get("explicit"))), track.get("popularity"),
         track.get("uri"), stamp, stamp, album.get("id"), album.get("album_type")),
    )
    catalog.derive(db, track["id"])
    return track["id"], not existed


def auto_role(kind: str, is_owned: bool, item_total: int, origin: str = "mine") -> str:
    if kind == "liked" or not is_owned or origin != "mine":
        return "intake"
    return "target" if item_total > TARGET_MIN_ITEMS else "intake"


# Spotify's own "Made for <you>" playlists. Narrower than MADE_FOR_YOU on purpose: that one also catches editorial
# lists ("This Is …", "… Radio"), which Spotify credits to itself rather than to you.
MADE_FOR_YOU_ONLY = re.compile(
    r"^(daily mix \d+|discover weekly|scopri ogni settimana|release radar|radar delle novit[aà]|on repeat|in repeat|"
    r"repeat rewind|time capsule|capsula del tempo|daylist|your top songs \d{4}|i tuoi brani preferiti( del)? \d{4}|"
    r"my playlist in a bottle( \d{4})?|la mia playlist futuristica( \d{4})?|brani piaciuti mix)$", re.IGNORECASE)
PROFILE_LOOKUPS = 10      # people resolved per sync: a few calls, never a burst that earns a 429
PROFILE_RETRY_DAYS = 7


def detect_origin(kind: str, owner_id: str | None, is_owned: bool, name: str, added_days: int) -> str:
    if kind == "liked":
        return "mine"
    if (owner_id or "").lower() == "spotify":
        return "spotify"
    if not is_owned:
        return "others"
    return "spotify" if added_days == 1 and MADE_FOR_YOU.match(name.strip()) else "mine"


def classify(db: sqlite3.Connection, playlist_id: int) -> None:
    """Refresh origin and contributors from the stored items; an auto role follows the origin (same transaction)."""
    p = db.execute("SELECT * FROM playlists WHERE id=?", (playlist_id,)).fetchone()
    days, adders, unknown = db.execute(
        """SELECT COUNT(DISTINCT substr(added_at, 1, 10)), COUNT(DISTINCT NULLIF(added_by, '')),
                  SUM(added_by IS NULL) FROM playlist_items WHERE playlist_id=?""", (playlist_id,)).fetchone()
    origin = p["origin"] if p["origin_source"] == "manual" else detect_origin(p["kind"], p["owner_id"], bool(p["is_owned"]), p["name"], days)
    contributors = 1 if p["kind"] == "liked" else (None if unknown else adders)
    role = auto_role(p["kind"], bool(p["is_owned"]), p["item_total"] or 0, origin) if p["role_source"] == "auto" else p["role"]
    db.execute("UPDATE playlists SET origin=?, contributors=?, role=? WHERE id=?", (origin, contributors, role, playlist_id))


def _ensure_playlist(db: sqlite3.Connection, user_id: str, spotify_id: str, kind: str, meta: dict, sync_id: str) -> sqlite3.Row:
    stamp = now()
    role = auto_role(kind, bool(meta["is_owned"]), meta["item_total"])
    db.execute(
        """INSERT INTO playlists(spotify_user_id, spotify_id, kind, name, description, owner_id, owner_name, is_owned,
             collaborative, role, item_total, last_seen_sync, created_at, updated_at, remove_after_move, image_url)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(spotify_user_id, spotify_id) DO UPDATE SET name=excluded.name, description=excluded.description,
             owner_id=excluded.owner_id, owner_name=excluded.owner_name, is_owned=excluded.is_owned,
             collaborative=excluded.collaborative, item_total=excluded.item_total, image_url=excluded.image_url, last_seen_sync=excluded.last_seen_sync,
             removed_remotely_at=NULL, updated_at=excluded.updated_at,
             role=CASE WHEN playlists.role_source='auto' THEN excluded.role ELSE playlists.role END""",
        (user_id, spotify_id, kind, meta["name"], meta.get("description"), meta.get("owner_id"), meta.get("owner_name"),
         int(bool(meta["is_owned"])), int(bool(meta.get("collaborative"))), role, meta["item_total"], sync_id, stamp, stamp,
         int((kind == "liked" or bool(meta["is_owned"])) and prefs.move_by_default(db)), meta.get("image_url")),  # D041/D042: move where allowed
    )
    return db.execute("SELECT * FROM playlists WHERE spotify_user_id=? AND spotify_id=?", (user_id, spotify_id)).fetchone()


def _replace_items(db: sqlite3.Connection, playlist_id: int, entries: list[tuple], sync_id: str) -> int:
    """entries: (track_id, added_at) or (track_id, added_at, added_by)."""
    before = {r[0] for r in db.execute("SELECT track_id FROM playlist_items WHERE playlist_id=?", (playlist_id,))}
    db.execute("DELETE FROM playlist_items WHERE playlist_id=?", (playlist_id,))
    db.executemany(
        "INSERT INTO playlist_items(playlist_id, position, track_id, added_at, added_by, last_seen_sync) VALUES (?, ?, ?, ?, ?, ?)",
        [(playlist_id, pos, e[0], e[1], e[2] if len(e) > 2 else None, sync_id) for pos, e in enumerate(entries)],
    )
    return len(before - {e[0] for e in entries})


def _read_entries(db: sqlite3.Connection, pages, stats: dict, stop_at: set[str] | None = None, adders: bool = False) -> list[tuple]:
    entries: list[tuple] = []
    for entry in pages:
        track_id, created = upsert_track(db, entry.get("item") or entry.get("track"))
        if not track_id:
            continue
        if stop_at is not None and track_id in stop_at:
            break
        stats["new_tracks"] += int(created)
        if adders:  # '' when Spotify gives no adder (old or generated items): known, but nobody
            entries.append((track_id, entry.get("added_at"), (entry.get("added_by") or {}).get("id") or ""))
        else:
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
    # Pages are fetched with no transaction open: a write lock held across network calls stalls the Board.
    known_ids = {t for t, _ in known}
    head = _take_until(client.pages("/me/tracks"), known_ids) if known else []
    full = None
    if not known or len(known) + len(head) != total:
        full = list(client.pages("/me/tracks"))
    with database.session() as db:
        if full is None:
            fresh = _read_entries(db, head, stats, stop_at=known_ids)
            merged = fresh + known
        else:
            fresh = _read_entries(db, full, {"new_tracks": 0} if known else stats)
            merged = fresh
        stats["removed_items"] += _replace_items(db, liked["id"], merged, sync_id)
        db.execute("UPDATE playlists SET item_total=?, snapshot_id=? WHERE id=?", (len(merged), f"liked-{len(merged)}", liked["id"]))
        classify(db, liked["id"])
        stats["saved_tracks"] = len(merged)
        stats["playlist_items"] += len(fresh)


def _take_until(pages, known_ids: set[str]) -> list[dict]:
    """Newest-first entries up to the first already-known track (not included)."""
    out = []
    for entry in pages:
        track = entry.get("item") or entry.get("track") or {}
        if track.get("id") in known_ids:
            break
        out.append(entry)
    return out


def sync_playlists(database: Database, client: SpotifyClient, user_id: str, sync_id: str, stats: dict) -> None:
    seen: set[str] = set()
    backfill = CONTRIBUTOR_BACKFILL
    for remote in client.pages("/me/playlists"):
        playlist_id = remote.get("id")
        if not playlist_id:
            continue
        seen.add(playlist_id)
        owner = remote.get("owner") or {}
        meta = {"name": remote.get("name") or "Senza nome", "description": remote.get("description"),
                "owner_id": owner.get("id"), "owner_name": owner.get("display_name"),
                "is_owned": owner.get("id") == user_id, "collaborative": remote.get("collaborative"),
                "image_url": pick_cover(remote.get("images")),
                "item_total": int(((remote.get("items") or remote.get("tracks") or {}).get("total")) or 0)}
        snapshot = remote.get("snapshot_id")
        stats["playlists"] += 1
        with database.session() as db:
            if owner.get("id") and owner.get("display_name"):  # the owner's name comes with the playlist: no lookup needed
                db.execute("INSERT INTO spotify_profiles(spotify_id, display_name, fetched_at) VALUES (?, ?, ?) "
                           "ON CONFLICT(spotify_id) DO UPDATE SET display_name=excluded.display_name, fetched_at=excluded.fetched_at",
                           (owner["id"], owner["display_name"], now()))
            local = _ensure_playlist(db, user_id, playlist_id, "playlist", meta, sync_id)
            classify(db, local["id"])
            unchanged = local["snapshot_id"] and local["snapshot_id"] == snapshot
            if unchanged and (local["contributors"] is not None or backfill <= 0):
                continue
            if unchanged:
                backfill -= 1
        # Read outside the write transaction, then store items + snapshot atomically.
        raw = list(client.pages(f"/playlists/{playlist_id}/items"))
        with database.session() as db:
            entries = _read_entries(db, raw, stats, adders=True)
            stats["removed_items"] += _replace_items(db, local["id"], entries, sync_id)
            db.execute("UPDATE playlists SET snapshot_id=?, item_total=? WHERE id=?", (snapshot, len(entries), local["id"]))
            classify(db, local["id"])
            stats["playlists_changed"] += 1
            stats["playlist_items"] += len(entries)
    with database.session() as db:
        rows = db.execute("SELECT id, spotify_id FROM playlists WHERE spotify_user_id=? AND kind='playlist' AND removed_remotely_at IS NULL",
                          (user_id,)).fetchall()
        for row in rows:
            if row["spotify_id"] not in seen:
                db.execute("UPDATE playlists SET removed_remotely_at=?, snapshot_id=NULL WHERE id=?", (now(), row["id"]))
    resolve_profiles(database, client, user_id)


def pick_cover(images: list[dict] | None) -> str | None:
    """The smallest image still sharp at 48-64 px on a dense screen (>= 160 wide); else whatever Spotify lists first."""
    usable = [i for i in images or [] if i.get("url")]
    sized = sorted((i for i in usable if (i.get("width") or 0) >= 160), key=lambda i: i["width"])
    return (sized or usable or [{}])[0].get("url")


def resolve_profiles(database: Database, client: SpotifyClient, user_id: str) -> int:
    """Learn the display name of collaborators (``added_by`` is only an id). Best effort, a few lookups per sync:
    the first rate limit or outage ends the pass, and a name Spotify won't give is not asked again for a week."""
    cutoff = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - PROFILE_RETRY_DAYS * 86400))
    with database.session() as db:
        ids = [r[0] for r in db.execute(
            """SELECT DISTINCT i.added_by FROM playlist_items i JOIN playlists p ON p.id = i.playlist_id
               WHERE p.spotify_user_id=? AND i.added_by != '' AND i.added_by NOT IN (?, 'spotify')
                 AND NOT EXISTS (SELECT 1 FROM spotify_profiles s WHERE s.spotify_id = i.added_by
                                 AND (s.display_name IS NOT NULL OR s.fetched_at > ?)) LIMIT ?""",
            (user_id, user_id, cutoff, PROFILE_LOOKUPS))]
    learned = 0
    for person in ids:
        try:
            name = client.get(f"/users/{quote(person, safe='')}").get("display_name")
        except SpotifyError as error:
            if error.status not in (403, 404):
                break
            name = None
        with database.session() as db:
            db.execute("INSERT INTO spotify_profiles(spotify_id, display_name, fetched_at) VALUES (?, ?, ?) "
                       "ON CONFLICT(spotify_id) DO UPDATE SET display_name=excluded.display_name, fetched_at=excluded.fetched_at",
                       (person, name, now()))
        learned += bool(name)
    return learned


def enqueue_audio(db: sqlite3.Connection) -> int:
    """Queue every track without an analysis row: a seed of each Target, the other Target tracks, Inbox tracks, the rest."""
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
    db.execute(
        """UPDATE audio_analysis_runs SET priority=? WHERE status='queued' AND priority<? AND track_id IN (
               SELECT i.track_id FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id WHERE p.role='target')""",
        (TARGET_MEMBER_PRIORITY, TARGET_MEMBER_PRIORITY),
    )
    return cursor.rowcount


RATE_LIMITED_UNTIL: dict[str, float] = {}  # user -> epoch; Spotify's Retry-After can be hours after a full sync


def run_sync(database: Database, client: SpotifyClient, user_id: str, trigger: str = "manual",
             after: Callable[[str], int] | None = None) -> dict:
    wait = RATE_LIMITED_UNTIL.get(user_id, 0) - time.time()
    if wait > 0:  # calling while banned only prolongs the ban: no request, no failed run
        resume = time.strftime("%H:%M", time.localtime(time.time() + wait))
        raise SpotifyError(429, f"Spotify asked us to wait: next sync after {resume}", wait, 429)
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
