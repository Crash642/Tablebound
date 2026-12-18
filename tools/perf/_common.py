"""Shared helpers of the PERF measurements (MAP-P01/P02/P04) on the rules v2 code path.

Everything runs in-process against the REAL app (app.main.create_app) on a TEMPORARY data folder through
Starlette's TestClient (loopback, no sockets). Nothing here touches the user's data folder.

* WriteMeter      counts real write transactions on the store's SQLAlchemy engine (event listeners) and,
                  independently, commits seen by a separate read-only sqlite3 connection (PRAGMA data_version).
* ApiDriver       the scripted player of tests/game/campaign_driver.Driver, but every command goes through
                  POST /api/v2/play/{pid}/commands (real revision/idempotency/policy/DB path); the driver only
                  reads the live state to path-find (svc.plays.load, a read).
"""

from __future__ import annotations

import json
import os
import sqlite3
import statistics
import sys
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
for p in (BACKEND, BACKEND / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from fastapi.testclient import TestClient  # noqa: E402
from app.game import builtin_campaigns as _bc  # noqa: E402
_bc.EXTRA_DIRS[:] = [ROOT / "backend" / "tests" / "fixtures" / "campaigns"]   # measured on the regression fixtures
_bc.EXTRA_CORE_DIRS[:] = [ROOT / "backend" / "tests" / "fixtures" / "library" / "core"]
from sqlalchemy import event  # noqa: E402

P = "/api/v2/play"
WRITE_PREFIXES = ("INSERT", "UPDATE", "DELETE", "REPLACE")


def git_sha() -> str:
    import subprocess
    try:
        return subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def git_dirty() -> list[str]:
    import subprocess
    try:
        out = subprocess.check_output(["git", "-C", str(ROOT), "status", "--porcelain", "--", "backend/app"],
                                      text=True)
        return [l for l in out.splitlines() if l.strip()]
    except Exception:  # noqa: BLE001
        return []


class LoopbackClient(TestClient):
    def __init__(self, app, **kw):
        super().__init__(app, base_url="http://127.0.0.1", **kw)

    def websocket_connect(self, url, *args, **kw):
        if url.startswith("/"):
            url = "ws://127.0.0.1" + url
        return super().websocket_connect(url, *args, **kw)


def pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    k = max(0, min(len(s) - 1, int(round(q / 100 * (len(s) - 1)))))
    return s[k]


def stats(xs: list[float], unit_scale: float = 1.0, nd: int = 2) -> dict:
    if not xs:
        return {"n": 0}
    ys = [x * unit_scale for x in xs]
    return {"n": len(ys), "p50": round(pct(ys, 50), nd), "p95": round(pct(ys, 95), nd), "max": round(max(ys), nd),
            "mean": round(statistics.fmean(ys), nd), "min": round(min(ys), nd)}


def file_sizes(data_dir: Path) -> dict:
    out = {}
    for suf in ("", "-wal", "-shm"):
        f = data_dir / f"tablebound2.db{suf}"
        out["db" + (suf.replace("-", "_") or "")] = f.stat().st_size if f.exists() else 0
    return out


def _param_bytes(params: Any) -> int:
    if params is None:
        return 0
    if isinstance(params, (list, tuple)):
        if params and isinstance(params[0], (list, tuple, dict)):
            return sum(_param_bytes(p) for p in params)
        vals = params
    elif isinstance(params, dict):
        vals = params.values()
    else:
        vals = [params]
    n = 0
    for v in vals:
        if isinstance(v, (str, bytes)):
            n += len(v.encode() if isinstance(v, str) else v)
        elif v is not None:
            n += 8
    return n


class WriteMeter:
    """Write statements / write transactions on one SQLAlchemy engine + an independent data_version probe."""

    def __init__(self, engine, db_path: Path) -> None:
        self.engine = engine
        self._lock = threading.Lock()
        self.reset()
        self._pending: dict[int, dict] = {}
        event.listen(engine, "before_cursor_execute", self._on_exec)
        event.listen(engine, "commit", self._on_commit)
        event.listen(engine, "rollback", self._on_rollback)
        uri = "file:" + db_path.resolve().as_posix() + "?mode=ro"
        self._probe = sqlite3.connect(uri, uri=True, check_same_thread=False)

    def reset(self) -> None:
        with getattr(self, "_lock", threading.Lock()):
            self.write_stmts = 0
            self.write_tx = 0
            self.commits = 0
            self.rollbacks = 0
            self.tx_bytes: list[int] = []
            self.tables: dict[str, int] = {}
            self.statements: list[str] = []

    def _on_exec(self, conn, cursor, statement, parameters, context, executemany):
        head = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else ""
        if head not in WRITE_PREFIXES:
            return
        toks = statement.replace("\n", " ").split()
        table = "?"
        for i, t in enumerate(toks):
            if t.upper() in ("INTO", "UPDATE", "FROM") and i + 1 < len(toks):
                table = toks[i + 1].strip('"')
                break
        with self._lock:
            self.write_stmts += 1
            self.tables[f"{head} {table}"] = self.tables.get(f"{head} {table}", 0) + 1
            if len(self.statements) < 50:
                self.statements.append(f"{head} {table}")
            pend = self._pending.setdefault(id(conn.connection.dbapi_connection), {"stmts": 0, "bytes": 0})
            pend["stmts"] += 1
            pend["bytes"] += _param_bytes(parameters)

    def _on_commit(self, conn):
        key = id(conn.connection.dbapi_connection)
        with self._lock:
            self.commits += 1
            pend = self._pending.pop(key, None)
            if pend and pend["stmts"]:
                self.write_tx += 1
                self.tx_bytes.append(pend["bytes"])

    def _on_rollback(self, conn):
        key = id(conn.connection.dbapi_connection)
        with self._lock:
            self.rollbacks += 1
            self._pending.pop(key, None)

    def data_version(self) -> int:
        return self._probe.execute("PRAGMA data_version").fetchone()[0]

    def snapshot(self) -> dict:
        with self._lock:
            return {"write_tx": self.write_tx, "write_stmts": self.write_stmts, "commits": self.commits,
                    "rollbacks": self.rollbacks, "tx_bytes": sum(self.tx_bytes), "n_tx_bytes": len(self.tx_bytes),
                    "data_version": self.data_version()}

    @staticmethod
    def delta(a: dict, b: dict) -> dict:
        return {k: b[k] - a[k] for k in a}

    def close(self) -> None:
        for name, fn in (("before_cursor_execute", self._on_exec), ("commit", self._on_commit),
                         ("rollback", self._on_rollback)):
            try:
                event.remove(self.engine, name, fn)
            except Exception:  # noqa: BLE001
                pass
        self._probe.close()


def table_stats(db_path: Path) -> dict:
    uri = "file:" + db_path.resolve().as_posix() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as c:
        out = {}
        for t, col in (("playthroughs", "state_json"), ("playthrough_commands", "result_json"),
                       ("playthrough_saves", "state_json")):
            n, total, mx = c.execute(f"SELECT count(*), coalesce(sum(length({col})),0), coalesce(max(length({col})),0)"
                                     f" FROM {t}").fetchone()
            out[t] = {"rows": n, f"sum_len_{col}": total, f"max_len_{col}": mx}
        out["page_size"] = c.execute("PRAGMA page_size").fetchone()[0]
        out["page_count"] = c.execute("PRAGMA page_count").fetchone()[0]
        return out


# ---------------------------------------------------------------------------------------------- lobby helpers

def solo_lobby(pc: TestClient, campaign_id: str, templates: list[str], *, mode: str = "solo",
               dice_mode: str = "digital", death_mode: str = "permadeath") -> str:
    r = pc.post(f"{P}/lobbies", json={"campaign_id": campaign_id, "version": 1, "mode": mode})
    assert r.status_code == 201, r.text
    pid = r.json()["playthrough_id"]
    cur = r.json()["settings"] | {"hero_count": len(templates), "dice_mode": dice_mode, "death_mode": death_mode}
    s = pc.put(f"{P}/{pid}/lobby/settings", json=cur)
    assert s.status_code == 200, s.text
    for i, t in enumerate(templates):
        seat = f"h{i + 1}"
        assert pc.post(f"{P}/{pid}/seats/{seat}/claim").status_code == 200
        r = pc.put(f"{P}/{pid}/seats/{seat}/hero", json={"template_id": t, "name": f"Герой{i + 1}"})
        assert r.status_code == 200, r.text
        assert pc.post(f"{P}/{pid}/seats/{seat}/ready", json={"ready": True}).status_code == 200
    r = pc.post(f"{P}/{pid}/start")
    assert r.status_code == 200, r.text
    return pid


# ---------------------------------------------------------------------------------------------- API driver

def make_api_driver_cls():
    from app.game.dice import CounterRng
    from app.game.engine import build_context
    from app.game.state import LogEntry, Playthrough
    from app.game.world import CampaignVersion
    from game.campaign_driver import INSTALLERS, SYSTEM, Driver

    class ApiDriver(Driver):
        """campaign_driver.Driver whose commands go through the real REST play API."""

        def __init__(self, client: TestClient, svc, pid: str, meter: WriteMeter | None = None,
                     headers: dict | None = None):
            self.client, self.svc, self.pid, self.meter, self.headers = client, svc, pid, meter, headers or {}
            version = CampaignVersion.model_validate(svc.plays.version_of(pid))
            self.ctx = build_context(version, SYSTEM, rng=CounterRng(), installers=INSTALLERS)
            self.logs: list[Any] = []
            self.commands = 0
            self.records: list[dict] = []
            self._reload()

        def _reload(self) -> None:
            info, st = self.svc.plays.load(self.pid)
            self.rev = info["revision"]
            self.state_len = len(json.dumps(st, ensure_ascii=False))
            self.pt = Playthrough.model_validate(st)

        def try_(self, cmd: dict):
            payload = {k: v for k, v in cmd.items() if k != "type"}
            body = {"command_id": uuid.uuid4().hex, "type": cmd["type"], "expected_revision": self.rev,
                    "payload": payload}
            before = self.meter.snapshot() if self.meter else None
            t0 = time.perf_counter()
            r = self.client.post(f"{P}/{self.pid}/commands", json=body, headers=self.headers)
            dt = time.perf_counter() - t0
            after = self.meter.snapshot() if self.meter else None
            self.commands += 1
            res = r.json()
            status = res.get("status") if r.status_code == 200 else f"http_{r.status_code}"
            scene_before = self.pt.scene
            self._reload()
            rec = {"type": cmd["type"], "status": status, "ms": dt * 1000, "state_len": self.state_len,
                   "scene": self.pt.scene, "scene_changed": scene_before != self.pt.scene,
                   "resp_bytes": len(r.content)}
            if before is not None:
                rec.update(WriteMeter.delta(before, after))
            self.records.append(rec)
            if status == "committed":
                logs = [LogEntry.model_validate(x) for x in res.get("log") or []]
                self.logs.extend(logs)
                return SimpleNamespace(ok=True, logs=logs, rejection=None, state=self.pt)
            err = res.get("error") or (res.get("detail") if isinstance(res, dict) else None) or {}
            return SimpleNamespace(ok=False, logs=[], rejection=err, state=self.pt)

    return ApiDriver


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def env_info() -> dict:
    import platform
    return {"python": sys.version.split()[0], "platform": platform.platform(), "cpu": platform.processor(),
            "cpus": os.cpu_count(), "sha": git_sha(), "dirty_backend_app": git_dirty()}
