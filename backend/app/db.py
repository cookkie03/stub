"""SQLite access and versioned migrations (D024): WAL, foreign keys, PRAGMA user_version."""
from __future__ import annotations

import logging
import os
import sqlite3
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path

from .legacy_schema import LEGACY_SCHEMA

log = logging.getLogger("curator.db")
SLOW_WRITE_SECONDS = 1.0  # a write transaction this long makes the Board's saves queue behind it
MIGRATIONS_DIR = Path(__file__).with_name("migrations")
CLASSIFICATION = 12  # the migration after which stored tags are adopted into the taxonomy
LEGACY_TABLES = ("playlists", "proposals", "audio_assets", "spotify_users", "sync_runs",
                 "spotify_tracks", "spotify_playlists", "spotify_playlist_items")


def now() -> str:
    return datetime.now(UTC).isoformat()


def migrations() -> list[tuple[int, Path]]:
    found = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        found.append((int(path.name.split("_", 1)[0]), path))
    return found


class Database:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 30000")
        return db

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        """Connection that commits on success, rolls back on error and always closes."""
        db = self.connect()
        started = time.monotonic()
        try:
            yield db
            changed = db.in_transaction
            db.commit()
            held = time.monotonic() - started
            if changed and held > SLOW_WRITE_SECONDS:
                caller = next((f for f in reversed(traceback.extract_stack()[:-1]) if not f.filename.endswith(("db.py", "contextlib.py"))), None)
                log.warning("slow write transaction", extra={"seconds": round(held, 2),
                            "caller": f"{Path(caller.filename).name}:{caller.name}" if caller else "?"})
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self) -> int:
        """Apply pending migrations; returns the resulting schema version."""
        db = self.connect()
        try:
            db.execute("PRAGMA journal_mode = WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            legacy = version == 0 and "spotify_tracks" in tables
            if legacy:
                db.execute("PRAGMA foreign_keys = OFF")
                db.executescript(LEGACY_SCHEMA)  # fill in tables a partial prototype never created
                columns = {r[1] for r in db.execute("PRAGMA table_info(proposals)")}
                for column in ("spotify_user_id", "spotify_track_id"):
                    if column not in columns:
                        db.execute(f"ALTER TABLE proposals ADD COLUMN {column} TEXT")
                for table in LEGACY_TABLES:
                    db.execute(f'ALTER TABLE "{table}" RENAME TO "legacy_{table}"')
            before = version
            for number, path in migrations():
                if number <= version:
                    continue
                if number == 2 and not legacy:
                    db.execute(f"PRAGMA user_version = {number}")
                    continue
                db.executescript("BEGIN;\n" + path.read_text() + f"\nPRAGMA user_version = {number};\nCOMMIT;")
            db.execute("PRAGMA foreign_keys = ON")
            version = db.execute("PRAGMA user_version").fetchone()[0]
        finally:
            db.close()
        from . import catalog, taxonomy
        from .vocabulary import seed_vocabulary

        with self.session() as conn:
            seed_vocabulary(conn)
            if before < CLASSIFICATION:
                taxonomy.adopt_existing(conn)
            else:
                taxonomy.seed(conn)
            catalog.refresh(conn)
        with suppress(OSError):
            os.chmod(self.path, 0o600)
        return version
