"""Follow-up: a migration backup is never overwritten. Found while re-running the T3 check on schema v6:
a migration that fails and a restart inside the same wall-clock second produced the same backup file
name, and the second backup (of the half-migrated DB) replaced the original pre-upgrade copy."""

import sqlite3
from datetime import datetime

from app.storage import migrations


class _Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 16, 9, 27, 33)


def _db(path, version):
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        c.execute("DELETE FROM schema_version")
        c.execute("INSERT INTO schema_version VALUES (?)", (version,))


def _ver(path):
    with sqlite3.connect(path) as c:
        return c.execute("SELECT version FROM schema_version").fetchone()[0]


def test_second_backup_in_the_same_second_keeps_the_first(tmp_path, monkeypatch):
    monkeypatch.setattr(migrations, "datetime", _Frozen)
    db, out = tmp_path / "tabletop.db", tmp_path / "backups"
    _db(db, 3)
    first = migrations.backup(db, out, "before-v6")
    _db(db, 5)  # the half-migrated state after a failed step
    second = migrations.backup(db, out, "before-v6")
    assert first != second and first.exists() and second.exists()
    assert _ver(first) == 3 and _ver(second) == 5
    assert len(list(out.glob("*.db"))) == 2
