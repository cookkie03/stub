"""Daily backup with rotation and a restore that brings the data back."""
from __future__ import annotations

import sqlite3

from backend.app import backup
from backend.app.db import Database


def test_backup_rotation_and_restore(tmp_path):
    db_path = tmp_path / "curator.db"
    database = Database(db_path)
    database.initialize()
    with database.session() as db:
        db.execute("INSERT INTO tag_vocabulary(tag_name, category, prompt) VALUES ('keepme', 'custom', 'x')")
    for _ in range(5):
        made = backup.backup(db_path, tmp_path / "backups")
    assert len(list((tmp_path / "backups").glob("curator-*.db"))) == backup.KEEP == 3
    assert backup.latest(tmp_path / "backups") == made
    assert oct(made.stat().st_mode & 0o777) == "0o600"
    with database.session() as db:
        db.execute("DELETE FROM tag_vocabulary")
    backup.restore(made, db_path)
    check = sqlite3.connect(db_path)
    assert check.execute("SELECT COUNT(*) FROM tag_vocabulary WHERE tag_name='keepme'").fetchone()[0] == 1
    check.close()


def test_restore_refuses_corrupt_backup(tmp_path):
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database" * 100)
    import pytest

    with pytest.raises(sqlite3.DatabaseError):
        backup.restore(bad, tmp_path / "x.db")
