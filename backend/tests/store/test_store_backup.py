"""Backups of the format-2 store (ported from the prototype migration-backup tests, ADR-0004 discipline):
an incomplete copy never looks like a backup, earlier backups stay byte for byte, a backup killed halfway
leaves only a dot-named .partial, two backups in the same second never replace each other."""

import hashlib
import sqlite3
import subprocess
import sys
import textwrap
import time
from datetime import datetime
from pathlib import Path

import pytest

from app.store import db as store_db
from app.store.db import backup, inspect_file, open_store


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _names(bdir: Path) -> list[str]:
    return sorted(p.name for p in bdir.glob("tablebound2-*.db"))


def _fill(store, rows: int) -> None:
    with sqlite3.connect(store.path) as c:
        c.execute("CREATE TABLE IF NOT EXISTS pad (x TEXT)")
        c.executemany("INSERT INTO pad VALUES (?)", [("x" * 1000,)] * rows)


def _disk_full_after(pages: int, bdir: Path):
    """sqlite3 as app.store.db sees it, but every database opened inside bdir may grow to `pages` only:
    SQLite itself then fails the copy with SQLITE_FULL."""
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


@pytest.fixture
def filled(tmp_path):
    s = open_store(tmp_path / "data", seed=False)
    _fill(s, 300)
    yield s
    s.close()


def test_a_failed_copy_leaves_no_backup_and_keeps_the_earlier_ones(filled, monkeypatch):
    bdir = filled.data_dir / "backups"
    good = backup(filled, "manual")
    good_sha = _sha(good)
    monkeypatch.setattr(store_db, "sqlite3", _disk_full_after(3, bdir))
    with pytest.raises(sqlite3.OperationalError, match="full"):
        backup(filled, "manual")
    assert _names(bdir) == [good.name], "an incomplete copy is lying under a backup name"
    assert _sha(good) == good_sha
    assert [p.name for p in bdir.iterdir()] == [good.name], "the failed copy left a temporary file"


def test_second_backup_in_the_same_second_keeps_the_first(filled, monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 17, 9, 27, 33)

    monkeypatch.setattr(store_db, "datetime", Frozen)
    first = backup(filled, "manual")
    _fill(filled, 5)
    second = backup(filled, "manual")
    assert first != second and first.exists() and second.exists()
    with sqlite3.connect(first) as a, sqlite3.connect(second) as b:
        assert a.execute("SELECT COUNT(*) FROM pad").fetchone()[0] == 300
        assert b.execute("SELECT COUNT(*) FROM pad").fetchone()[0] == 305


CHILD = textwrap.dedent("""
    import sys, time
    sys.path.insert(0, sys.argv[2])
    from app.store import db as store_db
    real = store_db.sqlite3.Connection.backup

    class Slow(store_db.sqlite3.Connection):  # the same copy, one page at a time, slowly
        def backup(self, target, **kw):
            return real(self, target, pages=1, sleep=0, progress=lambda *a: time.sleep(0.01))

    connect = store_db.sqlite3.connect
    class Shim:
        def __getattr__(self, n):
            return getattr(store_db.sqlite3, n)
        @staticmethod
        def connect(p, *a, **kw):
            return connect(p, *a, factory=Slow, **kw)
    store_db.sqlite3 = Shim()
    s = store_db.open_store(sys.argv[1], seed=False)
    print("start", flush=True)
    store_db.backup(s, "manual")
    print("done", flush=True)
""")


def test_a_backup_killed_halfway_never_looks_like_a_backup(tmp_path):
    s = open_store(tmp_path / "data", seed=False)
    _fill(s, 3000)
    bdir = s.data_dir / "backups"
    good = backup(s, "manual")
    good_sha = _sha(good)
    s.close()
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    backend = Path(store_db.__file__).resolve().parents[2]
    p = subprocess.Popen([sys.executable, str(script), str(s.data_dir), str(backend)], stdout=subprocess.PIPE, text=True)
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
    assert _names(bdir) == [good.name], "a half-written copy is lying under a backup name"
    assert all(f == good or (f.name.startswith(".") and ".partial" in f.name) for f in bdir.iterdir())  # +journal
    assert _sha(good) == good_sha
    s2 = open_store(tmp_path / "data", seed=False)
    try:
        nxt = backup(s2, "manual")  # the next attempt makes a complete backup
        assert inspect_file(nxt) == (2, 1)
        with sqlite3.connect(nxt) as c:
            assert c.execute("SELECT COUNT(*) FROM pad").fetchone()[0] == 3000
        assert _names(bdir) == sorted([good.name, nxt.name])
    finally:
        s2.close()


def test_backup_endpoint_is_gm_on_this_computer_only(client, lan_client):
    r = client.post("/api/v2/store/backup")
    assert r.status_code == 200 and r.json()["backup"].startswith("tablebound2-")
    assert lan_client.post("/api/v2/store/backup").status_code in (401, 403)
