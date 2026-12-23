"""D024: versioned migrations, legacy prototype DB -> v1 without losing rows."""
from __future__ import annotations

import sqlite3

import pytest

from backend.app.db import Database, migrations
from backend.app.legacy_schema import LEGACY_SCHEMA


def build_legacy(path):
    db = sqlite3.connect(path)
    db.executescript(LEGACY_SCHEMA)
    db.execute("INSERT INTO playlists(name, enabled, detail, created_at) VALUES ('garage club', 1, 'x', '2026-01-01')")
    db.execute("INSERT INTO spotify_users VALUES ('u1', 'Luca', 'mail@example.com', NULL, 'at', 'rt', '2026-01-01T00:00:00+00:00', 's', '2026-01-01')")
    for i in range(5):
        db.execute("INSERT INTO spotify_tracks VALUES ('u1', ?, ?, 'Artist', 'Alb', NULL, ?, 200000, '2026-01-01', 'sync1')",
                   (f"t{i}", f"Track {i}", f"spotify:track:t{i}"))
    db.execute("INSERT INTO spotify_playlists VALUES ('u1', 'pl1', 'garage club', 'Luca', 'snap1', 3, 'sync1')")
    for i in range(3):
        db.execute("INSERT INTO spotify_playlist_items VALUES ('u1', 'pl1', ?, ?, '2026-01-01', 'sync1')", (i, f"t{i}"))
    db.execute("INSERT INTO sync_runs VALUES ('sync1', 'u1', '2026-01-01', '2026-01-01', 'completed', 5, 1, 3, NULL)")
    db.execute("INSERT INTO proposals(title, artist, source, tags, destination, confidence, created_at) VALUES ('Seed', 'A', 'x', 'a', NULL, 50, '2026')")
    db.execute("""INSERT INTO proposals(title, artist, source, tags, destination, confidence, status, reason, created_at, applied_at, spotify_user_id, spotify_track_id)
                  VALUES ('Track 3', 'Artist', 'Libreria Spotify', 'da classificare', 'garage club', 0, 'approved', 'spotify-sync', '2026', '2026-02', 'u1', 't3')""")
    db.execute("""INSERT INTO proposals(title, artist, source, tags, destination, confidence, status, reason, created_at, spotify_user_id, spotify_track_id)
                  VALUES ('Track 4', 'Artist', 'Libreria Spotify', 'da classificare', NULL, 0, 'pending', 'spotify-sync', '2026', 'u1', 't4')""")
    db.execute("INSERT INTO audio_assets VALUES (1, 'demo.wav', '/app/data/audio/x.wav', 8, 'garage club', 78, '2026')")
    db.commit()
    db.close()


def count(db, table):
    return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_fresh_database_reaches_latest_version(tmp_path):
    database = Database(tmp_path / "curator.db")
    assert database.initialize() == migrations()[-1][0]
    with database.session() as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert count(db, "tag_vocabulary") > 20
        assert not db.execute("SELECT name FROM sqlite_master WHERE name LIKE 'legacy_%'").fetchall()
    assert database.initialize() == migrations()[-1][0]  # idempotent


def test_legacy_prototype_migrates_without_losing_rows(tmp_path):
    path = tmp_path / "curator.db"
    build_legacy(path)
    database = Database(path)
    database.initialize()
    with database.session() as db:
        assert count(db, "spotify_users") == 1
        assert db.execute("SELECT email FROM spotify_users").fetchone()[0] is None  # D020: no email kept in v1
        assert count(db, "tracks") == 5
        assert count(db, "playlist_items") == 3
        assert count(db, "sync_runs") == 1
        real = db.execute("SELECT track_id, status, target_playlist_id FROM proposals ORDER BY track_id").fetchall()
        assert [(r[0], r[1]) for r in real] == [("t3", "applied"), ("t4", "pending")]
        assert real[0][2] is not None  # destination resolved by name
        # every prototype row is still there for audit
        for table, n in {"legacy_proposals": 3, "legacy_playlists": 1, "legacy_audio_assets": 1,
                         "legacy_spotify_tracks": 5, "legacy_spotify_playlist_items": 3}.items():
            assert count(db, table) == n
        assert db.execute("SELECT snapshot_id FROM playlists WHERE spotify_id='pl1'").fetchone()[0] is None
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_partial_prototype_without_proposal_columns(tmp_path):
    path = tmp_path / "curator.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE spotify_tracks (spotify_user_id TEXT, spotify_track_id TEXT, name TEXT, artists TEXT, album_name TEXT, artwork_url TEXT, uri TEXT, duration_ms INTEGER, added_at TEXT, last_seen_sync TEXT)")
    db.execute("CREATE TABLE proposals (id INTEGER PRIMARY KEY, title TEXT, artist TEXT, source TEXT, tags TEXT, destination TEXT, confidence INTEGER, status TEXT, reason TEXT, created_at TEXT, applied_at TEXT)")
    db.commit()
    db.close()
    assert Database(path).initialize() == migrations()[-1][0]


def build_v10(path):
    """A database as production had it before D053: decisions shared by every Inbox, one Target per proposal."""
    db = sqlite3.connect(path)
    for number, file in migrations():
        if number <= 10 and number != 2:
            db.executescript(file.read_text())
    db.execute("PRAGMA user_version = 10")
    stamp = "2026-01-01T00:00:00+00:00"
    db.execute("INSERT INTO spotify_users VALUES ('u', 'U', NULL, NULL, 'at', 'rt', ?, '', ?, ?)", (stamp, stamp, stamp))
    for pid, role in ((1, "target"), (2, "target"), (3, "intake"), (4, "intake")):
        db.execute("""INSERT INTO playlists(id, spotify_user_id, spotify_id, name, role, created_at, updated_at)
                      VALUES (?, 'u', ?, ?, ?, ?, ?)""", (pid, f"p{pid}", f"P{pid}", role, stamp, stamp))
    rows = [(10, "twice", 3, 1, "rejected", None), (11, "twice", 4, 1, "rejected", None), (12, "waiting", 3, 2, "pending", 1),
            (13, "done", 3, 1, "applied", 0), (14, "ready", 4, 2, "approved", None), (15, "gone", 3, 1, "skipped", None),
            (16, "nowhere", 3, None, "pending", None)]
    for track in {r[1] for r in rows} | {"orphan"}:
        db.execute("INSERT INTO tracks(id, title, artists, created_at, updated_at) VALUES (?, ?, 'A', ?, ?)", (track, track, stamp, stamp))
    for pid, track, source, target, status, keep in rows:
        db.execute("""INSERT INTO proposals(id, spotify_user_id, track_id, source_playlist_id, target_playlist_id, confidence, match_reasons,
                        alternatives, status, created_at, updated_at, decided_at, applied_at, apply_note, keep_in_source)
                      VALUES (?, 'u', ?, ?, ?, 70, '["r"]', '[{"playlist_id": 2, "confidence": 3}]', ?, ?, ?, ?, ?, ?, ?)""",
                   (pid, track, source, target, status, stamp, stamp, None if status == "pending" else stamp,
                    stamp if status == "applied" else None, "ALREADY_IN_TARGET" if status == "skipped" else None, keep))
    for track, target, decision in (("twice", 1, "rejected"), ("done", 1, "approved"), ("ready", 2, "approved"),
                                    ("gone", 1, "approved"), ("orphan", 2, "rejected")):
        db.execute("INSERT INTO decisions(spotify_user_id, track_id, target_playlist_id, decision, decided_at) VALUES ('u', ?, ?, ?, ?)",
                   (track, target, decision, stamp))
    db.commit()
    db.close()


OLD_COLUMNS = """id, spotify_user_id, track_id, source_playlist_id, target_playlist_id, confidence, match_reasons, alternatives,
                 status, created_at, updated_at, decided_at, applied_at, apply_note, keep_in_source"""


def test_pair_migration_keeps_every_proposal_and_decision(tmp_path):
    path = tmp_path / "curator.db"
    build_v10(path)
    with sqlite3.connect(path) as db:
        before = db.execute(f"SELECT {OLD_COLUMNS} FROM proposals ORDER BY id").fetchall()
    database = Database(path)
    assert database.initialize() == migrations()[-1][0]
    with database.session() as db:
        assert [tuple(r) for r in db.execute(f"SELECT {OLD_COLUMNS} FROM proposals ORDER BY id")] == before
        decisions = {(r[0], r[1], r[2], r[3]) for r in db.execute("SELECT track_id, source_playlist_id, target_playlist_id, decision FROM decisions")}
        assert decisions == {("twice", 3, 1, "rejected"), ("twice", 4, 1, "rejected"), ("done", 3, 1, "approved"),
                             ("ready", 4, 2, "approved"), ("gone", 3, 1, "approved"), ("orphan", None, 2, "rejected")}
        # the same track and source may now go to a second Target, but the same triple only once
        insert = """INSERT INTO proposals(spotify_user_id, track_id, source_playlist_id, target_playlist_id, created_at, updated_at)
                    VALUES ('u', 'waiting', 3, ?, 'x', 'x')"""
        db.execute(insert, (1,))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(insert, (2,))
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_history_starts_from_the_decisions_already_made(tmp_path):
    path = tmp_path / "curator.db"
    build_v10(path)
    database = Database(path)
    database.initialize()
    with database.session() as db:
        events = [tuple(r) for r in db.execute("SELECT track_id, source_playlist_id, target_playlist_id, status FROM decision_events ORDER BY id")]
        assert {r[0] for r in db.execute("SELECT DISTINCT origin FROM decision_events")} == {"migration"}
    assert sorted(events, key=str) == sorted([
        ("twice", 3, 1, "rejected"), ("twice", 4, 1, "rejected"), ("ready", 4, 2, "approved"), ("orphan", None, 2, "rejected"),
        ("done", 3, 1, "approved"), ("done", 3, 1, "applied"), ("gone", 3, 1, "approved"), ("gone", 3, 1, "skipped")], key=str)
    assert events.index(("done", 3, 1, "approved")) < events.index(("done", 3, 1, "applied"))
    assert events.index(("gone", 3, 1, "approved")) < events.index(("gone", 3, 1, "skipped"))
