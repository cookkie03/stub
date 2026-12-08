"""SQLite access: one short-lived connection per unit of work."""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

INITIAL_PLAYLISTS = [
    ("mākę mɜ fēəl", 1, "Festival mainstage · Golden Era"),
    ("mainstage 2.0", 1, "Festival moderno"),
    ("groove club", 1, "Club, house e groove"),
    ("slow burn", 1, "Elettronica emotiva"),
    ("golden hour", 1, "Atmosferica · sunset"),
    ("archivio", 0, "Playlist temporanea"),
]

INITIAL_PROPOSALS = [
    ("Velvet Moon", "Lena Rivers", "Chill Vibes", "dreamy,indie,notte", "slow burn", 92),
    ("Echoes in Motion", "Kai Stone", "Discover Weekly", "electronic,uplifting,club", "mainstage 2.0", 88),
    ("Better Days", "Nora Fields", "Release Radar", "pop,feel good,mattina", "golden hour", 76),
    ("Midnight Again", "The Polar Lights", "On Repeat", "indie,melancholic,notte", "mākę mɜ fēəl", 90),
    ("City Rhythm", "Jules Carter", "Daily Mix 1", "house,groove,strumentale", "groove club", 82),
    ("Falling Further", "Elise Mono", "Chill Vibes", "ambient,chill,notte", "slow burn", 71),
]

LEGACY_SCHEMA = """
CREATE TABLE IF NOT EXISTS playlists (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1, detail TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, artist TEXT NOT NULL,
  source TEXT NOT NULL, tags TEXT NOT NULL, destination TEXT,
  confidence INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  reason TEXT NOT NULL DEFAULT 'seed', created_at TEXT NOT NULL,
  applied_at TEXT, spotify_user_id TEXT, spotify_track_id TEXT
);
CREATE TABLE IF NOT EXISTS audio_assets (
  id INTEGER PRIMARY KEY, filename TEXT NOT NULL, stored_path TEXT NOT NULL,
  duration_seconds REAL, classification TEXT NOT NULL,
  confidence INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS spotify_users (
  spotify_id TEXT PRIMARY KEY, display_name TEXT NOT NULL,
  email TEXT, image_url TEXT, access_token TEXT NOT NULL,
  refresh_token TEXT, expires_at TEXT NOT NULL, scopes TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_runs (
  id TEXT PRIMARY KEY, spotify_user_id TEXT NOT NULL, started_at TEXT NOT NULL,
  completed_at TEXT, status TEXT NOT NULL, saved_tracks INTEGER NOT NULL DEFAULT 0,
  playlists INTEGER NOT NULL DEFAULT 0, playlist_items INTEGER NOT NULL DEFAULT 0,
  error TEXT
);
CREATE TABLE IF NOT EXISTS spotify_tracks (
  spotify_user_id TEXT NOT NULL, spotify_track_id TEXT NOT NULL,
  name TEXT NOT NULL, artists TEXT NOT NULL, album_name TEXT,
  artwork_url TEXT, uri TEXT, duration_ms INTEGER, added_at TEXT,
  last_seen_sync TEXT NOT NULL, PRIMARY KEY(spotify_user_id, spotify_track_id)
);
CREATE TABLE IF NOT EXISTS spotify_playlists (
  spotify_user_id TEXT NOT NULL, spotify_playlist_id TEXT NOT NULL,
  name TEXT NOT NULL, owner_name TEXT, snapshot_id TEXT,
  item_total INTEGER NOT NULL DEFAULT 0, last_seen_sync TEXT NOT NULL,
  PRIMARY KEY(spotify_user_id, spotify_playlist_id)
);
CREATE TABLE IF NOT EXISTS spotify_playlist_items (
  spotify_user_id TEXT NOT NULL, spotify_playlist_id TEXT NOT NULL,
  position INTEGER NOT NULL, spotify_track_id TEXT, added_at TEXT,
  last_seen_sync TEXT NOT NULL, PRIMARY KEY(spotify_user_id, spotify_playlist_id, position)
);
"""


def now() -> str:
    return datetime.now(UTC).isoformat()


class Database:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        """Connection that commits on success and always closes."""
        db = self.connect()
        try:
            yield db
            db.commit()
        finally:
            db.close()

    def initialize(self) -> None:
        with self.session() as db:
            db.executescript(LEGACY_SCHEMA)
            if not db.execute("SELECT 1 FROM playlists LIMIT 1").fetchone():
                db.executemany(
                    "INSERT INTO playlists(name, enabled, detail, created_at) VALUES (?, ?, ?, ?)",
                    [(name, enabled, detail, now()) for name, enabled, detail in INITIAL_PLAYLISTS],
                )
            if not db.execute("SELECT 1 FROM proposals LIMIT 1").fetchone():
                db.executemany(
                    """INSERT INTO proposals(title, artist, source, tags, destination, confidence, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    [(*proposal, now()) for proposal in INITIAL_PROPOSALS],
                )
