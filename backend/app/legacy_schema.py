"""DDL of the prototype database (pre-v1). Used only to migrate old volumes (002)."""

LEGACY_SCHEMA = """
CREATE TABLE IF NOT EXISTS playlists (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1, detail TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS proposals (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, artist TEXT NOT NULL,
  source TEXT NOT NULL, tags TEXT NOT NULL, destination TEXT,
  confidence INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  reason TEXT NOT NULL DEFAULT 'seed', created_at TEXT NOT NULL,
  applied_at TEXT, spotify_user_id TEXT, spotify_track_id TEXT);
CREATE TABLE IF NOT EXISTS audio_assets (
  id INTEGER PRIMARY KEY, filename TEXT NOT NULL, stored_path TEXT NOT NULL,
  duration_seconds REAL, classification TEXT NOT NULL,
  confidence INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS spotify_users (
  spotify_id TEXT PRIMARY KEY, display_name TEXT NOT NULL,
  email TEXT, image_url TEXT, access_token TEXT NOT NULL,
  refresh_token TEXT, expires_at TEXT NOT NULL, scopes TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sync_runs (
  id TEXT PRIMARY KEY, spotify_user_id TEXT NOT NULL, started_at TEXT NOT NULL,
  completed_at TEXT, status TEXT NOT NULL, saved_tracks INTEGER NOT NULL DEFAULT 0,
  playlists INTEGER NOT NULL DEFAULT 0, playlist_items INTEGER NOT NULL DEFAULT 0, error TEXT);
CREATE TABLE IF NOT EXISTS spotify_tracks (
  spotify_user_id TEXT NOT NULL, spotify_track_id TEXT NOT NULL,
  name TEXT NOT NULL, artists TEXT NOT NULL, album_name TEXT,
  artwork_url TEXT, uri TEXT, duration_ms INTEGER, added_at TEXT,
  last_seen_sync TEXT NOT NULL, PRIMARY KEY(spotify_user_id, spotify_track_id));
CREATE TABLE IF NOT EXISTS spotify_playlists (
  spotify_user_id TEXT NOT NULL, spotify_playlist_id TEXT NOT NULL,
  name TEXT NOT NULL, owner_name TEXT, snapshot_id TEXT,
  item_total INTEGER NOT NULL DEFAULT 0, last_seen_sync TEXT NOT NULL,
  PRIMARY KEY(spotify_user_id, spotify_playlist_id));
CREATE TABLE IF NOT EXISTS spotify_playlist_items (
  spotify_user_id TEXT NOT NULL, spotify_playlist_id TEXT NOT NULL,
  position INTEGER NOT NULL, spotify_track_id TEXT, added_at TEXT,
  last_seen_sync TEXT NOT NULL, PRIMARY KEY(spotify_user_id, spotify_playlist_id, position));
"""
