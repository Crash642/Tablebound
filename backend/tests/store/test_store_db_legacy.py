"""New format-2 file, refusal of foreign files, kept infra tables, backups, legacy prototype DB (A01, A10)."""

import hashlib
import os
import sqlite3
import subprocess
import sys
import textwrap
from contextlib import closing
from pathlib import Path

import pytest

from app.store import legacy
from app.store.db import DB_NAME, backup, inspect_file, open_store
from app.store.errors import Conflict, Invalid, NotFound, StoreFormatError

BACKEND = Path(__file__).resolve().parents[2]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _make_proto(folder: Path) -> Path:
    """A prototype-looking database file (a real SQLite file with the old 'sessions' table)."""
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / "tabletop.db"
    with closing(sqlite3.connect(p)) as c:
        c.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, revision INT, state_json TEXT)")
        c.execute("INSERT INTO sessions VALUES ('s1', 3, '{\"name\": \"old\"}')")
        c.commit()
    return p


def test_new_store_created_format2_schema1(tmp_path):
    s = open_store(tmp_path, seed=False)
    try:
        assert s.created and (tmp_path / DB_NAME).is_file()
        assert inspect_file(tmp_path / DB_NAME) == (2, 1)
        tables = {r[0] for r in s.engine.connect().exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"definitions", "maps", "campaigns", "campaign_versions", "playthroughs", "playthrough_commands",
                "playthrough_saves", "app_settings", "assets", "devices", "pairing_codes",
                "projection_profiles"} <= tables
        assert not {"sessions", "saves", "adventure_saves", "commands"} & tables   # no prototype play tables
    finally:
        s.close()
    s2 = open_store(tmp_path, seed=False)      # reopening is not a creation
    assert not s2.created
    s2.close()


def test_prototype_db_untouched_and_never_opened_as_format2(tmp_path):
    proto = _make_proto(tmp_path)
    before = (_sha(proto), proto.stat().st_mtime_ns, proto.stat().st_size)
    s = open_store(tmp_path, seed=False)
    st = legacy.status(tmp_path)
    s.close()
    assert st["present"] and st["files"][0]["name"] == "tabletop.db" and st["files"][0]["size_bytes"] == before[2]
    assert (_sha(proto), proto.stat().st_mtime_ns, proto.stat().st_size) == before
    assert "path" not in str(st).lower() or str(tmp_path) not in str(st)   # no absolute paths reported


def test_foreign_file_named_tablebound2_refused_unchanged(tmp_path):
    proto = _make_proto(tmp_path)
    fake = tmp_path / DB_NAME
    fake.write_bytes(proto.read_bytes())       # the prototype copied under the new name
    h = _sha(fake)
    with pytest.raises(StoreFormatError):
        open_store(tmp_path, seed=False)
    assert _sha(fake) == h
    garbage = tmp_path / "g"
    garbage.mkdir()
    (garbage / DB_NAME).write_bytes(b"not a database at all")
    with pytest.raises(StoreFormatError):
        open_store(garbage, seed=False)
    assert (garbage / DB_NAME).read_bytes() == b"not a database at all"


def test_newer_schema_refused(tmp_path):
    s = open_store(tmp_path, seed=False)
    s.set_meta("schema", "99")
    s.close()
    with pytest.raises(StoreFormatError):
        open_store(tmp_path, seed=False)


def test_infra_services_work_on_the_new_file(tmp_path):
    from app.services import settings as settings_svc
    from app.services.auth import AuthService

    s = open_store(tmp_path, seed=False)
    try:
        auth = AuthService(s.sm)
        code, _ = auth.create_pairing()
        dev, token = auth.pair(code, "Телефон")
        assert auth.resolve(token).device_id == dev
        assert auth.pair(code, "второй") is None
        with s.sm() as db:
            cfg = settings_svc.load(db)
            settings_svc.store(db, cfg)
            db.commit()
    finally:
        s.close()


def test_backup_is_complete_and_partial_never_looks_valid(tmp_path):
    s = open_store(tmp_path, seed=False)
    try:
        b = backup(s, "test")
        assert b.name.startswith("tablebound2-") and b.suffix == ".db"
        assert inspect_file(b) == (2, 1)
        assert not list((tmp_path / "backups").glob("*.partial"))
        b2 = backup(s, "test")
        assert b2 != b and b.exists()             # never replaces an earlier backup
    finally:
        s.close()


def test_seed_on_first_creation_only(tmp_path, monkeypatch):
    import json

    from app.store import library

    core = tmp_path / "core"
    core.mkdir()
    (core / "x.json").write_text(json.dumps([{"id": "item.c", "kind": "item", "name": "Свеча", "origin": "builtin"}]),
                                 encoding="utf-8")
    monkeypatch.setattr(library, "CORE_DIR", core)
    s = open_store(tmp_path / "d")
    assert s.seed_report["imported"] == 1
    s.close()
    (core / "y.json").write_text(json.dumps([{"id": "item.d", "kind": "item", "name": "Факел"}]), encoding="utf-8")
    s = open_store(tmp_path / "d")
    assert s.seed_report == {} and library.Library(s).search()["total"] == 1
    s.close()


# ------------------------------------------------------------------------------- legacy archive

def test_archive_requires_confirmation_and_moves_only_by_rename(tmp_path):
    proto = _make_proto(tmp_path)
    (tmp_path / "tabletop.db-wal").write_bytes(b"wal")
    h = _sha(proto)
    with pytest.raises(Invalid):
        legacy.archive(tmp_path, "tabletop.db", confirm=False)
    with pytest.raises(Invalid):
        legacy.archive(tmp_path, "../secret.db", confirm=True)
    assert proto.exists()
    res = legacy.archive(tmp_path, "tabletop.db", confirm=True)
    moved = tmp_path / res["folder"] / "tabletop.db"
    assert not proto.exists() and moved.exists() and _sha(moved) == h
    assert (tmp_path / res["folder"] / "tabletop.db-wal").read_bytes() == b"wal"
    assert legacy.status(tmp_path)["present"] is False
    assert legacy.status(tmp_path)["archives"] == [res["folder"].split("/")[1]]
    with pytest.raises(NotFound):
        legacy.archive(tmp_path, "tabletop.db", confirm=True)


def test_archive_has_no_in_use_flag_any_more(tmp_path):
    """The app no longer holds the prototype file open, so the archive call has no 'in use by the app'
    switch; the only refusal left is a file another program really holds (next test)."""
    import inspect

    assert "in_use" not in inspect.signature(legacy.archive).parameters
    proto = _make_proto(tmp_path)
    res = legacy.archive(tmp_path, "tabletop.db", confirm=True)
    assert not proto.exists() and res["files"][0] == "tabletop.db"


@pytest.mark.skipif(os.name != "nt", reason="Windows refuses to rename a file open in SQLite")
def test_archive_of_open_file_moves_nothing(tmp_path):
    proto = _make_proto(tmp_path)
    with closing(sqlite3.connect(proto)) as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("SELECT * FROM sessions").fetchall()
        f = open(proto, "rb")  # an open handle without FILE_SHARE_DELETE, like the running prototype store
        try:
            with pytest.raises(Conflict):
                legacy.archive(tmp_path, "tabletop.db", confirm=True)
        finally:
            f.close()
        assert proto.exists()
        archived = [p for p in (tmp_path / "legacy-archive").rglob("*") if p.is_file()]
        assert archived == []                      # nothing half-moved


# ------------------------------------------------------------------------------- instance lock

CHILD = textwrap.dedent("""
    import sys
    sys.path.insert(0, sys.argv[1])
    folder = sys.argv[2]
    from app.storage import instance_lock
    from app.store.db import open_store
    try:
        s = open_store(folder, take_lock=True, seed=False)
    except instance_lock.AlreadyRunning:
        print("refused", flush=True)
        sys.exit(3)
    print("ok", flush=True)
    sys.stdin.readline()
    s.close()
""")


def test_instance_lock_guards_the_new_file(tmp_path):
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    folder = tmp_path / "data"
    env = dict(os.environ, PYTHONUTF8="1")
    start = lambda f: subprocess.Popen([sys.executable, str(script), str(BACKEND), str(f)], env=env,  # noqa: E731
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       text=True, encoding="utf-8")
    first = start(folder)
    try:
        assert first.stdout.readline().strip() == "ok", first.stderr.read()
        h = _sha(folder / DB_NAME)
        second = start(folder)
        out, err = second.communicate(timeout=60)
        assert second.returncode == 3 and "refused" in out, err
        assert _sha(folder / DB_NAME) == h          # the refused process did not touch the store
        other = start(tmp_path / "other")           # a different folder is independent
        assert other.stdout.readline().strip() == "ok"
        other.communicate("\n", timeout=60)
        assert other.returncode == 0
    finally:
        if first.poll() is None:
            first.communicate("\n", timeout=60)
    assert first.returncode == 0


def test_real_core_corpus_seeds_cleanly(tmp_path):
    from app.store import library

    if not library.CORE_DIR.is_dir():
        pytest.skip("core corpus not generated in this checkout")
    s = open_store(tmp_path)
    try:
        r = s.seed_report
        assert r["imported"] > 0 and r["conflicts"] == [] and r["invalid"] == [], {k: r[k] for k in ("invalid",
                                                                                                    "conflicts")}
        assert library.Library(s).search()["total"] == r["imported"]
    finally:
        s.close()
