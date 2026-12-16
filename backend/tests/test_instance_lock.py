"""One TABLEBOUND per data folder, between processes (owner decision, follow-up 3).

Every check runs real separate Python processes on folders in tmp_path, never on the user's data.
"""

import hashlib
import os
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

from test_g0 import _make_v2

from app.main import create_app
from app.storage import instance_lock, migrations

BACKEND = Path(migrations.__file__).resolve().parents[2]

CHILD = textwrap.dedent("""
    import sys
    sys.path.insert(0, sys.argv[1])
    mode, folder = sys.argv[2], sys.argv[3]
    from app.storage import instance_lock
    try:
        if mode == "lock":
            instance_lock.acquire(folder)
        else:  # the app as the launcher and the dev server start it: the real data folder from the env
            from app.main import create_app
            create_app()
    except instance_lock.AlreadyRunning as e:
        print("refused", e, flush=True)
        sys.exit(3)
    print("ok", flush=True)
    if mode != "app-once":
        sys.stdin.readline()  # hold the folder until told to exit normally
""")


def _start(tmp_path: Path, mode: str, folder: Path | str) -> subprocess.Popen:
    script = tmp_path / "child.py"
    if not script.exists():
        script.write_text(CHILD, encoding="utf-8")
    env = dict(os.environ, TABLETOP_DATA_DIR=str(folder), PYTHONUTF8="1")
    return subprocess.Popen([sys.executable, str(script), str(BACKEND), mode, str(folder)], env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8")


def _crash(p: subprocess.Popen) -> None:
    """Kill the whole process tree: a venv python.exe on Windows is a launcher with the real
    interpreter as its child, and a crash takes both."""
    if p.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        else:
            p.kill()
    p.wait(30)


def _first_line(p: subprocess.Popen, timeout: float = 60) -> str:
    box: list[str] = []
    t = threading.Thread(target=lambda: box.append(p.stdout.readline().strip()), daemon=True)
    t.start()
    t.join(timeout)
    return box[0] if box else "<no answer>"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _backups(folder: Path) -> list[Path]:
    return sorted((folder / "backups").glob("tabletop-*.db"))


def test_a_second_start_never_touches_a_folder_in_use_and_the_lock_ends_with_the_process(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    _make_v2(folder)  # an old database: a start that got through would back it up and migrate it
    db_sha = _sha(folder / "tabletop.db")
    holder = _start(tmp_path, "lock", folder)
    procs = [holder]
    try:
        _check_refusal_and_release(tmp_path, folder, db_sha, holder, procs)
    finally:
        for p in procs:
            _crash(p)


def _check_refusal_and_release(tmp_path, folder, db_sha, holder, procs):
    assert _first_line(holder) == "ok"
    second = _start(tmp_path, "app-once", folder)
    procs.append(second)
    line = _first_line(second)
    assert line.startswith("refused") and second.wait(30) == 3 and "уже запущен" in line
    assert _sha(folder / "tabletop.db") == db_sha, "the refused start changed the database"
    assert not _backups(folder), "the refused start made a backup"

    _crash(holder)  # a crash: the OS drops the lock, the leftover file blocks nothing
    assert (folder / instance_lock.LOCK_NAME).exists()
    app = _start(tmp_path, "app", folder)
    procs.append(app)
    assert _first_line(app) == "ok"
    assert len(_backups(folder)) == 1  # this start owned the folder: one backup, one migration
    app.communicate("\n", timeout=30)  # a normal exit drops it too
    assert app.returncode == 0
    again = _start(tmp_path, "lock", folder)
    procs.append(again)
    assert _first_line(again) == "ok"
    again.communicate("\n", timeout=30)


def test_two_simultaneous_starts_on_one_folder_one_wins_and_migrates_once(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    _make_v2(folder)
    ps = [_start(tmp_path, "app", folder) for _ in range(2)]
    lines = sorted(_first_line(p).split(" ")[0] for p in ps)
    try:
        assert lines == ["ok", "refused"], lines
        assert len(_backups(folder)) == 1
    finally:
        for p in ps:
            _crash(p)


def test_other_folders_run_side_by_side_and_another_spelling_is_the_same_folder(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    holder = _start(tmp_path, "lock", a)
    assert _first_line(holder) == "ok"
    try:
        other = _start(tmp_path, "lock", b)
        assert _first_line(other) == "ok"  # independent folders (tests, a second profile) do not interfere
        other.communicate("\n", timeout=30)
        respelled = str(a / ".." / "a").upper() if os.name == "nt" else str(a / ".." / "a")
        same = _start(tmp_path, "lock", respelled)
        assert _first_line(same).startswith("refused")
        assert same.wait(30) == 3
    finally:
        _crash(holder)


def test_the_same_process_may_take_its_own_lock_again_and_test_folders_are_not_locked(tmp_path):
    instance_lock.acquire(tmp_path / "x")
    instance_lock.acquire(tmp_path / "x")  # the launcher, then create_app in the same process
    create_app(tmp_path / "y")  # an explicit folder (tests): no lock taken
    assert not (tmp_path / "y" / instance_lock.LOCK_NAME).exists()
