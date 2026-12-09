"""Background work wired to the app: scheduled sync, audio worker, backups, logging."""
from __future__ import annotations

import json
import logging
import os
import sys
import time
from datetime import UTC, datetime

from . import auth, backup, proposals, sync
from .config import Settings
from .db import Database
from .scheduler import Jobs

log = logging.getLogger("curator")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {"ts": datetime.now(UTC).isoformat(timespec="milliseconds"), "level": record.levelname,
                   "logger": record.name, "msg": record.getMessage()}
        for key in ("job", "user", "track", "status", "duration_ms", "path", "method", "seconds", "caller", "error"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    root = logging.getLogger("curator")
    if any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    root.propagate = False


def sync_all(settings: Settings, database: Database, jobs: Jobs) -> dict:
    with database.session() as db:
        users = [r[0] for r in db.execute("SELECT spotify_id FROM spotify_users")]
    done = 0
    for uid in users:
        def one(uid=uid):
            return sync.run_sync(database, auth.client_for(settings, database, uid), uid, "scheduler",
                                 after=lambda u: proposals.regenerate(database, u))
        if jobs.run_locked(f"sync:{uid}", one):
            done += 1
    return {"users": len(users), "synced": done}


def start(settings: Settings, database: Database, jobs: Jobs) -> None:
    jobs.every("sync", settings.sync_interval_minutes * 60, lambda: sync_all(settings, database, jobs), initial_delay=20)
    jobs.daily("backup", 4, lambda: str(backup.backup(settings.db_path, settings.backup_dir)))
    if settings.audio_enabled:
        from .audio import worker

        os.environ.setdefault("CURATOR_DATA_DIR", str(settings.data_dir))  # CLAP text cache, spawned children
        worker.recover_stale(database)
        jobs.every("audio", 2, lambda: worker.drain(settings, database, after=lambda: _regenerate_all(database)), initial_delay=30)
    log.info("scheduler started", extra={"job": "scheduler"})


REGENERATE_EVERY = 300  # s: new analyses refine proposals a little at a time; the full re-rank costs seconds
_last_regenerate = 0.0


def _regenerate_all(database: Database, force: bool = False) -> int:
    """Re-rank every user's Inbox, at most once per REGENERATE_EVERY when triggered by the audio worker."""
    global _last_regenerate
    if not force and time.monotonic() - _last_regenerate < REGENERATE_EVERY:
        return 0
    _last_regenerate = time.monotonic()
    with database.session() as db:
        users = [r[0] for r in db.execute("SELECT spotify_id FROM spotify_users")]
    return sum(proposals.regenerate(database, uid) for uid in users)
