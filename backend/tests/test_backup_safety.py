"""A migration backup that did not complete must never look like a backup (follow-up 3, owner item 3).

A failed copy (an SQLite error, a full disk, a killed process) leaves no file under a backup name,
earlier backups stay byte for byte, and a failed backup stops the upgrade before it changes anything.
"""

import hashlib
import sqlite3
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from app.main import create_app
from app.storage import migrations


def _db(path: Path, rows: int = 200, version: int | None = None) -> Path:
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE t (x TEXT)")
        c.executemany("INSERT INTO t VALUES (?)", [("x" * 1000,)] * rows)
        if version is not None:
            c.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
            c.execute("INSERT INTO schema_version VALUES (?)", (version,))
    return path


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _disk_full_after(pages: int, bdir: Path):
    """sqlite3 as migrations sees it, but every database opened inside bdir may grow to `pages` only:
    SQLite itself then fails the copy with SQLITE_FULL ("database or disk is full")."""
    real = sqlite3.connect

    class Shim:
        def __getattr__(self, name):
            return getattr(sqlite3, name)

        @staticmethod
        def connect(path, *a, **kw):
            conn = real(path, *a, **kw)
            if Path(path).parent == bdir:
                conn.execute(f"PRAGMA max_page_count = {pages}")
            return conn

    return Shim()


def _backup_names(bdir: Path) -> list[str]:
    return sorted(p.name for p in bdir.glob("tabletop-*.db"))


def test_a_failed_copy_leaves_no_backup_and_keeps_the_earlier_ones(tmp_path, monkeypatch):
    src, bdir = _db(tmp_path / "tabletop.db"), tmp_path / "backups"
    good = migrations.backup(src, bdir, "before-v3")
    good_sha = _sha(good)
    monkeypatch.setattr(migrations, "sqlite3", _disk_full_after(3, bdir))
    with pytest.raises(sqlite3.OperationalError, match="full"):
        migrations.backup(src, bdir, "before-v3")
    assert _backup_names(bdir) == [good.name], "an incomplete copy is lying under a backup name"
    assert _sha(good) == good_sha
    assert [p.name for p in bdir.iterdir()] == [good.name], "the failed copy left a temporary file"


def test_a_failed_backup_stops_the_upgrade_before_it_changes_anything(data_dir, monkeypatch):
    db = _db(data_dir / "tabletop.db", version=migrations.LATEST - 1)
    bdir = data_dir / "backups"
    monkeypatch.setattr(migrations, "sqlite3", _disk_full_after(3, bdir))
    with pytest.raises(sqlite3.OperationalError, match="full"):
        create_app(data_dir)
    with sqlite3.connect(db) as c:  # (opening switched the file to WAL; the data must be as it was)
        assert c.execute("SELECT version FROM schema_version").fetchone()[0] == migrations.LATEST - 1
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert tables == {"t", "schema_version"} and c.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 200
    assert not list(bdir.glob("tabletop-*.db"))


CHILD = textwrap.dedent("""
    import sys, time
    from pathlib import Path
    sys.path.insert(0, sys.argv[3])
    from app.storage import migrations
    real = migrations.sqlite3.Connection.backup

    class Slow(migrations.sqlite3.Connection):  # the same copy, one page at a time, slowly
        def backup(self, target, **kw):
            return real(self, target, pages=1, sleep=0, progress=lambda *a: time.sleep(0.01))

    connect = migrations.sqlite3.connect
    class Shim:
        def __getattr__(self, n):
            return getattr(migrations.sqlite3, n)
        @staticmethod
        def connect(p, *a, **kw):
            return connect(p, *a, factory=Slow, **kw)
    migrations.sqlite3 = Shim()
    print("start", flush=True)
    migrations.backup(Path(sys.argv[1]), Path(sys.argv[2]), "before-v3")
    print("done", flush=True)
""")


def test_a_backup_killed_halfway_never_looks_like_a_backup(tmp_path):
    src, bdir = _db(tmp_path / "tabletop.db", rows=3000), tmp_path / "backups"
    good = migrations.backup(src, bdir, "before-v3")
    good_sha = _sha(good)
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    backend = Path(migrations.__file__).resolve().parents[2]
    p = subprocess.Popen([sys.executable, str(script), str(src), str(bdir), str(backend)],
                         stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "start"
        end = time.monotonic() + 30
        while time.monotonic() < end:  # wait until the copy is really under way
            if any(f != good and f.stat().st_size > 64 * 1024 for f in bdir.iterdir()):
                break
            time.sleep(0.02)
        else:
            pytest.fail("the child never started copying")
        p.kill()
    finally:
        p.wait(10)
    assert p.returncode != 0
    assert _backup_names(bdir) == [good.name], "a half-written copy is lying under a backup name"
    assert _sha(good) == good_sha
    nxt = migrations.backup(src, bdir, "before-v3")  # the next start makes a complete backup
    with sqlite3.connect(nxt) as c:
        assert c.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 3000
    assert _backup_names(bdir) == sorted([good.name, nxt.name])
