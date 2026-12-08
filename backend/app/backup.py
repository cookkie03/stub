"""Daily SQLite backups with the online backup API (consistent under WAL), 7 kept."""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

KEEP = 7


def backup(db_path: Path, backup_dir: Path, keep: int = KEEP) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"curator-{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}.db"
    source = sqlite3.connect(db_path)
    dest = sqlite3.connect(target)
    try:
        source.backup(dest)
    finally:
        dest.close()
        source.close()
    target.chmod(0o600)
    for old in sorted(backup_dir.glob("curator-*.db"))[:-keep]:
        old.unlink()
    return target


def latest(backup_dir: Path) -> Path | None:
    found = sorted(backup_dir.glob("curator-*.db"))
    return found[-1] if found else None


def restore(backup_path: Path, db_path: Path) -> None:
    """Replace the live database with a backup (run with the app stopped)."""
    check = sqlite3.connect(backup_path)
    try:
        if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError(f"backup corrotto: {backup_path}")
    finally:
        check.close()
    source = sqlite3.connect(backup_path)
    dest = sqlite3.connect(db_path)
    try:
        source.backup(dest)
    finally:
        dest.close()
        source.close()
