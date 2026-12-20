"""GPT-05: realistic soak of the REAL app — shipped campaigns played to the end by paired phones over real sockets.

The app is started as a subprocess (uvicorn ``app.main:create_app --factory``) on free ports with a fresh temporary
data folder (TABLETOP_DATA_DIR) and the LAN listener on 127.0.0.1 (TABLETOP_LAN_HOST/PORT); the owner's data folder
is never opened. Every round plays each configured table to the end (victory / defeat / the auto-player stops):

* «Ведьмы» and «Царство теней», in no-GM mode and in GM mode (the GM acknowledges from the computer and from a
  paired GM-remote phone); a lobby with one paired LAN phone per hero (invitation -> /pair -> seat -> hero -> ready),
  a WebSocket per phone, the computer and a display screen (/ws/v2/playthroughs/{pid}).
* decisions by tools/balance/agent.PartyAgent (``observable``: each hero decides from its own hero view); every
  command is POSTed by the phone that owns the hero (GM acknowledgements by the computer / GM remote) through
  /api/v2/play/{pid}/commands. The agent's view is checked against the hero view the phone got over its WebSocket.
* chaos, counted apart from play: periodic WS drops (clean close and abrupt socket shutdown) and reconnects,
  save -> exit -> resume of the playthrough (all sockets must be closed by the server and reopened), and probe
  commands (duplicate replay, stale revision, unknown type, malformed payload, another hero's command,
  command_id reuse, out-of-turn) that must change nothing and push nothing.

Measured: server RSS / private bytes / handle count over time and per round (leak trend), command latency
(POST -> response) and WS latency (POST -> view of that revision on every socket), DB + WAL size before / after (and
after a clean server shutdown), server-side ESTABLISHED sockets vs client-side open sockets after the clients close,
log seq uniqueness / contiguity (server registry, REST results, every socket), inventory reconciled against the
log, quest rewards at most once, server log tracebacks.

WS log delivery (audit F09) is counted per socket, apart from duplicates: LOST = a server log entry this socket's
audience may read, with seq after the socket's first view and up to its last view's ``log_seq``, that never
arrived on it; LOST ACROSS RECONNECTS = the same over all sockets one phone/screen opened in a row (a reconnect
sends ``log_since`` = the last seq it holds, as a client that wants no hole does).

The client reads the authoritative state for path-finding (and the checks) from the SQLite file with short
read-only connections (the same read p01/p04 do in-process); it never writes it.

Run (from the repo root, with the backend venv):
    backend/.venv/Scripts/python tools/perf/p05_soak.py [--rounds 4] [--max-minutes 40] [--out test-results/rework/soak]
Writes ``p05_soak.json`` (everything, incl. time series) and ``p05_soak.md`` (short summary) into --out.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import re
import signal
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
import warnings
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx

warnings.filterwarnings("ignore", category=DeprecationWarning)   # websockets/starlette API notices
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect as ws_connect

from _common import BACKEND, ROOT, env_info, file_sizes, stats, write_json

sys.path.insert(0, str(ROOT))

P = "/api/v2/play"
TEMPLATES = {
    "warrior": "hero_template.warrior.veteran", "healer": "hero_template.healer.field_medic",
    "guardian": "hero_template.guardian.bulwark", "mage": "hero_template.mage.cryomancer",
    "paladin": "hero_template.paladin.crusader", "ranger": "hero_template.ranger.pathfinder",
}
# (campaign, mode, party) of one round; parties that usually finish (balance matrix), 2 and 3 phones
TABLES = (
    ("witches", "no_gm", ("warrior", "healer", "guardian")),
    ("shadow_kingdom", "no_gm", ("warrior", "mage")),
    ("witches", "gm", ("guardian", "paladin")),
    ("shadow_kingdom", "gm", ("warrior", "healer", "ranger")),
)
# item_removed: an item taken by a rule (quest hand-over, interaction cost), with its count (engine effects.py)
ITEM_IN, ITEM_OUT = {"item_gained"}, {"item_used_up", "item_delivered", "item_removed"}


# ============================================================================ process / OS measurements
class _PMC(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong), ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t), ("PrivateUsage", ctypes.c_size_t)]


def proc_mem(pid: int) -> dict | None:
    """Working set (RSS), private bytes, peak WS and handle count of a process (Windows API; psutil elsewhere)."""
    if os.name == "nt":
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        h = k32.OpenProcess(0x1000 | 0x0010, False, pid)   # QUERY_LIMITED_INFORMATION | VM_READ
        if not h:
            return None
        try:
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            if not k32.K32GetProcessMemoryInfo(ctypes.c_void_p(h), ctypes.byref(pmc), pmc.cb):
                return None
            hc = ctypes.c_ulong(0)
            k32.GetProcessHandleCount(ctypes.c_void_p(h), ctypes.byref(hc))
            return {"rss": pmc.WorkingSetSize, "private": pmc.PrivateUsage, "peak_rss": pmc.PeakWorkingSetSize,
                    "handles": hc.value}
        finally:
            k32.CloseHandle(ctypes.c_void_p(h))
    try:
        import psutil  # type: ignore
        p = psutil.Process(pid)
        mi = p.memory_info()
        return {"rss": mi.rss, "private": getattr(mi, "private", mi.rss), "peak_rss": None, "handles": p.num_fds()}
    except Exception:  # noqa: BLE001
        return None


def tcp_table() -> list[tuple[str, str, str, int]]:
    """(local, remote, state, pid) of every TCP v4 socket (netstat -ano)."""
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                         encoding="ascii", errors="replace").stdout
    rows = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 5 and parts[0] == "TCP" and parts[4].isdigit():
            rows.append((parts[1], parts[2], parts[3], int(parts[4])))
    return rows


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """The real app in a subprocess (own process group: a CTRL_BREAK stops it cleanly, WAL checkpointed)."""

    def __init__(self, data_dir: Path, log_path: Path) -> None:
        self.data_dir, self.log_path = data_dir, log_path
        self.port, self.lan_port = free_port(), free_port()
        while self.lan_port == self.port:
            self.lan_port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.lan_base = f"http://127.0.0.1:{self.lan_port}"
        env = {k: v for k, v in os.environ.items() if not k.startswith("TABLETOP_")}
        env.update(TABLETOP_DATA_DIR=str(data_dir), TABLETOP_LAN_HOST="127.0.0.1",
                   TABLETOP_LAN_PORT=str(self.lan_port), PYTHONUNBUFFERED="1")
        self.log = open(log_path, "w", encoding="utf-8", errors="replace")
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--app-dir", str(BACKEND),
             "--host", "127.0.0.1", "--port", str(self.port), "--log-level", "warning"],
            cwd=str(ROOT), env=env, stdout=self.log, stderr=subprocess.STDOUT, creationflags=flags)
        self.pid: int | None = None

    def wait_ready(self, timeout: float = 90) -> float:
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            if self.proc.poll() is not None:
                raise RuntimeError(f"server exited with {self.proc.returncode}; see {self.log_path.name}")
            with contextlib.suppress(httpx.HTTPError):
                if httpx.get(self.base + "/api/health", timeout=2).status_code == 200:
                    break
            time.sleep(0.3)
        else:
            raise RuntimeError("server did not answer /api/health")
        ready = time.perf_counter() - t0
        # the process that listens (on Windows the venv python.exe is a launcher; the interpreter is its child)
        for local, _, st, pid in tcp_table():
            if st == "LISTENING" and local == f"127.0.0.1:{self.port}":
                self.pid = pid
        if self.pid is None:
            self.pid = self.proc.pid
        return ready

    def sockets(self) -> dict:
        """Server-side TCP sockets of the app's two listeners by state (ESTABLISHED = live HTTP/WS connections)."""
        mine = {f"127.0.0.1:{self.port}": "main", f"127.0.0.1:{self.lan_port}": "lan"}
        c: Counter = Counter()
        for local, _, st, pid in tcp_table():
            if local in mine and st != "LISTENING" and (pid == self.pid or pid == 0):
                c[f"{mine[local]}:{st}"] += 1
        return dict(c)

    def stop(self, timeout: float = 25) -> dict:
        t0 = time.perf_counter()
        clean = False
        if self.proc.poll() is None:
            with contextlib.suppress(Exception):
                if os.name == "nt":
                    self.proc.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    self.proc.send_signal(signal.SIGINT)
            try:
                self.proc.wait(timeout)
                clean = True
            except subprocess.TimeoutExpired:
                # only our own process tree
                if os.name == "nt":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True)
                else:
                    self.proc.kill()
                self.proc.wait(10)
        # the interpreter child of the launcher must be gone too
        for _ in range(40):
            if self.pid is None or proc_mem(self.pid) is None:
                break
            time.sleep(0.25)
        self.log.close()
        return {"clean": clean, "seconds": round(time.perf_counter() - t0, 2), "returncode": self.proc.returncode}


class Sampler(threading.Thread):
    def __init__(self, server: Server, every: float = 2.0) -> None:
        super().__init__(daemon=True)
        self.server, self.every = server, every
        self.samples: list[dict] = []
        self.marks: list[dict] = []
        self.stop_ev = threading.Event()
        self.t0 = time.perf_counter()
        self.phase = "start"

    def sample(self, sockets: bool = False) -> dict:
        m = proc_mem(self.server.pid) or {}
        s = {"t": round(time.perf_counter() - self.t0, 1), "phase": self.phase, **m,
             **file_sizes(self.server.data_dir)}
        if sockets:
            s["sockets"] = self.server.sockets()
        return s

    def run(self) -> None:
        n = 0
        while not self.stop_ev.wait(self.every):
            n += 1
            with contextlib.suppress(Exception):
                self.samples.append(self.sample(sockets=n % 5 == 0))

    def mark(self, label: str, **extra) -> dict:
        s = self.sample(sockets=True) | {"label": label, **extra}
        self.marks.append(s)
        return s


# ============================================================================ DB reads (read-only, short)
class DbReader:
    def __init__(self, db_path: Path) -> None:
        self.uri = "file:" + db_path.resolve().as_posix() + "?mode=ro"

    def q(self, sql: str, *args) -> list[tuple]:
        for attempt in range(20):
            try:
                c = sqlite3.connect(self.uri, uri=True, timeout=5)
                try:
                    return c.execute(sql, args).fetchall()
                finally:
                    c.close()
            except sqlite3.OperationalError:
                if attempt == 19:
                    raise
                time.sleep(0.05)
        return []

    def play(self, pid: str) -> tuple[int, str, str]:
        (rev, status, sj), = self.q("SELECT revision, status, state_json FROM playthroughs WHERE id=?", pid)
        return rev, status, sj

    def result(self, pid: str, command_id: str) -> dict | None:
        rows = self.q("SELECT result_json FROM playthrough_commands WHERE playthrough_id=? AND command_id=?",
                      pid, command_id)
        return json.loads(rows[0][0]) if rows else None

    def version(self, pid: str) -> dict:
        (dj,), = self.q("SELECT v.data_json FROM playthroughs p JOIN campaign_versions v ON "
                        "v.campaign_id=p.campaign_id AND v.version=p.campaign_version WHERE p.id=?", pid)
        return json.loads(dj)

    def counts(self) -> dict:
        out = {}
        for t in ("playthroughs", "playthrough_commands", "playthrough_saves", "play_devices", "play_invites",
                  "play_lobbies", "play_seats"):
            with contextlib.suppress(Exception):
                out[t] = self.q(f"SELECT count(*) FROM {t}")[0][0]
        return out


# ============================================================================ WebSocket client
class Ws:
    """One client socket; a thread receives and timestamps every message."""

    def __init__(self, url: str, name: str, kind: str, auth: dict, hero: str | None = None,
                 log_since: int | None = None) -> None:
        self.name, self.kind, self.hero = name, kind, hero
        self.cond = threading.Condition()
        self.msgs = 0
        self.bytes = 0
        self.types: Counter = Counter()
        self.views = 0
        self.max_rev = -1
        self.rev_ts: dict[int, float] = {}
        self.last_view: dict | None = None
        self.last_status: str | None = None
        self.hello: dict | None = None
        self.log_seen: dict[int, str] = {}
        self.dup_log = 0
        self.marks: list[tuple[int, int | None]] = []     # (revision, log_seq) of every view, in arrival order
        self.same_rev_views = 0
        self.closed: dict | None = None
        self.t_open = time.perf_counter()
        self.first_view_ms: float | None = None
        self.pongs = 0
        self.errors: list[dict] = []
        self.ws = ws_connect(url, open_timeout=10, close_timeout=3, max_size=None, ping_interval=20)
        self.ws.send(json.dumps({"type": "auth", **auth, **({"log_since": log_since} if log_since is not None else {})}))
        self.t = threading.Thread(target=self._run, daemon=True)
        self.t.start()

    def _run(self) -> None:
        code = None
        try:
            for raw in self.ws:
                ts = time.perf_counter()
                m = json.loads(raw)
                with self.cond:
                    self.msgs += 1
                    self.bytes += len(raw.encode() if isinstance(raw, str) else raw)
                    t = m.get("type")
                    self.types[t] += 1
                    if t == "hello":
                        self.hello = m
                    elif t == "pong":
                        self.pongs += 1
                    elif t == "error":
                        self.errors.append(m.get("error"))
                    elif t == "view":
                        self.views += 1
                        rev = m.get("revision", -1)
                        if self.first_view_ms is None:
                            self.first_view_ms = (ts - self.t_open) * 1000
                        if rev <= self.max_rev:
                            self.same_rev_views += 1
                        else:
                            self.max_rev = rev
                            self.rev_ts.setdefault(rev, ts)
                        self.last_view = m
                        self.last_status = m.get("status")
                        self.marks.append((rev, m.get("log_seq")))
                        for e in m.get("log") or []:
                            key = json.dumps(e, sort_keys=True, ensure_ascii=False)
                            s = e.get("seq")
                            if s in self.log_seen:
                                self.dup_log += 1
                            self.log_seen[s] = key
                    self.cond.notify_all()
        except ConnectionClosed:
            pass
        except Exception as e:  # noqa: BLE001 - abrupt shutdown from our side
            code = type(e).__name__
        finally:
            with self.cond:
                self.closed = {"code": self.ws.close_code, "reason": self.ws.close_reason, "local_error": code,
                               "t": time.perf_counter()}
                self.cond.notify_all()

    @property
    def open(self) -> bool:
        return self.closed is None

    def wait_rev(self, rev: int, timeout: float) -> float | None:
        with self.cond:
            self.cond.wait_for(lambda: self.max_rev >= rev or self.closed is not None, timeout)
            return next((self.rev_ts[r] for r in sorted(self.rev_ts) if r >= rev), None)

    def wait_first_view(self, timeout: float = 10) -> bool:
        with self.cond:
            return self.cond.wait_for(lambda: self.last_view is not None or self.closed is not None, timeout) \
                and self.last_view is not None

    def wait_closed(self, timeout: float) -> bool:
        with self.cond:
            return self.cond.wait_for(lambda: self.closed is not None, timeout)

    def ping(self) -> None:
        with contextlib.suppress(Exception):
            self.ws.send(json.dumps({"type": "ping"}))

    def close(self, abrupt: bool = False) -> None:
        if abrupt:
            with contextlib.suppress(Exception):
                self.ws.socket.shutdown(socket.SHUT_RDWR)
            with contextlib.suppress(Exception):
                self.ws.socket.close()
        else:
            with contextlib.suppress(Exception):
                self.ws.close(1000)
        self.t.join(5)


# ============================================================================ the soak
def strip_view(v: dict) -> dict:
    """A hero view as compared between the agent and the phone: presentation blocks added by the play layer out."""
    v = {k: x for k, x in v.items() if k not in ("display", "table", "remote")}
    names = v.get("names")
    if isinstance(names, dict):
        v["names"] = {k: ({kk: vv for kk, vv in e.items() if kk != "icon"} if isinstance(e, dict) else e)
                      for k, e in names.items()}
    return json.loads(json.dumps(v, ensure_ascii=False, default=str))


def _first_diff(a: Any, b: Any, path: str = "") -> str:
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                return f"{path}.{k} missing on {'agent' if k not in a else 'phone'}"
            if a[k] != b[k]:
                return _first_diff(a[k], b[k], f"{path}.{k}")
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return _first_diff(x, y, f"{path}[{i}]")
    return f"{path}: {str(a)[:80]} != {str(b)[:80]}"


class Soak:
    def __init__(self, args, server: Server, sampler: Sampler) -> None:
        self.args, self.server, self.sampler = args, server, sampler
        self.db = DbReader(server.data_dir / "tablebound2.db")
        # global measurements
        self.cmd_ms: dict[str, list[float]] = defaultdict(list)       # agent commands by type (POST -> response)
        self.ws_ms: dict[str, list[float]] = defaultdict(list)        # POST start -> view of that revision, by socket kind
        self.ws_missing: Counter = Counter()
        self.commands: Counter = Counter()                             # agent commands by type
        self.cmd_status: Counter = Counter()
        self.rejections: Counter = Counter()
        self.probe: dict[str, Counter] = defaultdict(Counter)          # probe kind -> outcome code
        self.probe_ms: list[float] = []
        self.probe_bad: list[dict] = []
        self.reconnects = Counter()
        self.reconnect_ms: list[float] = []
        self.reconnect_bad: list[dict] = []
        self.resumes = Counter()
        self.resume_bad: list[dict] = []
        self.save_ms: list[float] = []
        self.resume_ms: list[float] = []
        self.view_checks = Counter()
        self.view_diffs: list[str] = []
        self.integrity: dict[str, list] = defaultdict(list)
        self.checked: Counter = Counter()                              # how much each integrity check looked at
        self.runs: list[dict] = []

    # ------------------------------------------------------------------ HTTP helpers
    def pc_client(self) -> httpx.Client:
        return httpx.Client(base_url=self.server.base, timeout=30)

    def lan_client(self, token: str | None = None) -> httpx.Client:
        h = {"Authorization": f"Bearer {token}"} if token else {}
        return httpx.Client(base_url=self.server.lan_base, timeout=30, headers=h)

    def ws_url(self, lan: bool, pid: str) -> str:
        port = self.server.lan_port if lan else self.server.port
        return f"ws://127.0.0.1:{port}/ws/v2/playthroughs/{pid}"

    # ------------------------------------------------------------------ one table, start to end
    def run_table(self, rnd: int, cid: str, mode: str, party: tuple[str, ...]) -> dict:
        from tools.balance import agent as agent_mod
        t_run = time.perf_counter()
        run = SimpleNamespace(cid=cid, mode=mode, party=party, round=rnd, phones={}, pc=None, sockets={},
                              pid=None, remote=None, notes=Counter(), last_body=None, last_client=None,
                              server_logs={}, rewards=Counter(), old_ws=[])
        rep: dict[str, Any] = {"round": rnd, "campaign": cid, "mode": mode, "party": list(party)}
        pc = run.pc = self.pc_client()
        try:
            ver = next(c["latest_version"] for c in pc.get("/api/v2/campaigns").json() if c["id"] == cid)
            r = pc.post(f"{P}/lobbies", json={"campaign_id": cid, "version": ver, "mode": mode})
            assert r.status_code == 201, r.text
            pid = run.pid = r.json()["playthrough_id"]
            cur = r.json()["settings"] | {"hero_count": len(party), "display": True}
            r = pc.put(f"{P}/{pid}/lobby/settings", json=cur)
            assert r.status_code == 200, r.text
            # the computer and the display screen join first, as at a real table
            self.open_ws(run, "pc", lan=False, auth={"token": None, "as": "pc"}, kind="gm" if mode == "gm" else "pc")
            self.open_ws(run, "display", lan=False, auth={"token": None, "as": "display"}, kind="display")
            for i, short in enumerate(party):
                seat = f"h{i + 1}"
                code = pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).json()["code"]
                anon = self.lan_client()
                b = anon.post(f"{P}/pair", json={"code": code, "name": f"Телефон {seat}"})
                anon.close()
                assert b.status_code == 200, b.text
                tok = b.json()["token"]
                cl = self.lan_client(tok)
                run.phones[seat] = SimpleNamespace(seat=seat, token=tok, client=cl, device=b.json()["device_id"])
                self.open_ws(run, seat, lan=True, auth={"token": tok}, kind="hero", hero=seat)
                assert cl.post(f"{P}/{pid}/seats/{seat}/claim").status_code == 200
                r = cl.put(f"{P}/{pid}/seats/{seat}/hero", json={"template_id": TEMPLATES[short],
                                                                  "name": f"{short.title()} {seat}"})
                assert r.status_code == 200, r.text
                assert cl.post(f"{P}/{pid}/seats/{seat}/ready", json={"ready": True}).status_code == 200
            if mode == "gm":
                code = pc.post(f"{P}/{pid}/invitations", json={"role": "gm_remote"}).json()["code"]
                anon = self.lan_client()
                b = anon.post(f"{P}/pair", json={"code": code, "name": "Пульт"}).json()
                anon.close()
                run.remote = SimpleNamespace(token=b["token"], client=self.lan_client(b["token"]),
                                             device=b["device_id"])
                self.open_ws(run, "remote", lan=True, auth={"token": b["token"]}, kind="remote")
            r = pc.post(f"{P}/{pid}/start")
            assert r.status_code == 200, r.text
            for w in run.sockets.values():
                w.wait_first_view(10)
            _, _, sj = self.db.play(pid)
            rep["heroes"] = json.loads(sj).get("heroes")
            version = agent_mod.CampaignVersion.model_validate(self.db.version(pid))
            drv = make_driver(self, run, version)
            agent_mod_driver = agent_mod.Driver
            agent_mod.Driver = lambda *a, **k: drv
            try:
                ag = SoakAgent(self, run, version, [TEMPLATES[s] for s in party], seed=1000 * rnd + len(self.runs),
                               knowledge=agent_mod.OBSERVABLE, mode=mode)
            finally:
                agent_mod.Driver = agent_mod_driver
            res = ag.play(self.args.budget)
            m = agent_mod.run_metrics(ag, res)
            rep.update(outcome=res.get("outcome"), unfinished=res.get("unfinished"), detail=res.get("detail"),
                       rounds=m.get("rounds"), scenes=m.get("scenes"), commands=drv.commands,
                       committed=drv.committed, final_revision=drv.rev,
                       heroes_alive={h: c["alive"] for h, c in (m.get("heroes") or {}).items()})
            self.check_server_log(run, drv)
            # end of the evening: the computer saves (if the game is not over) and everybody leaves
            if res.get("outcome") is None and drv.pt.pending is None:
                r = pc.post(f"{P}/{pid}/save-and-finish", json={"expected_revision": drv.rev})
                rep["final_save"] = r.status_code
        except Exception:
            rep["error"] = traceback.format_exc()[-2500:]
        finally:
            rep.update(self.teardown(run))
            rep["seconds"] = round(time.perf_counter() - t_run, 1)
            rep["notes"] = dict(run.notes)
        return rep

    # ------------------------------------------------------------------ sockets
    def open_ws(self, run, name: str, *, lan: bool, auth: dict, kind: str, hero: str | None = None,
                after: Ws | None = None) -> Ws:
        """``after``: the socket this one replaces — its last log seq is sent as ``log_since`` (F09)."""
        since = next((ls for _, ls in reversed(after.marks) if ls is not None), None) if after is not None else None
        w = Ws(self.ws_url(lan, run.pid), name, kind, auth, hero, log_since=since)
        run.sockets[name] = w
        run.notes["ws_opened"] += 1
        return w

    def drop_and_reconnect(self, run, drv, name: str, abrupt: bool) -> None:
        """A phone loses its socket; the game goes on (one command from another device if possible); it comes back."""
        old = run.sockets[name]
        old.close(abrupt=abrupt)
        run.old_ws.append(old)
        self.reconnects["abrupt" if abrupt else "clean"] += 1
        # the server must forget it (device shown offline) — hub detach
        dev = run.phones[name].device if name in run.phones else run.remote.device
        t0 = time.perf_counter()
        gone = False
        while time.perf_counter() - t0 < 5:
            d = run.pc.get(f"{P}/{run.pid}/devices").json()["devices"]
            if not any(x["id"] == dev and x["connected"] for x in d):
                gone = True
                break
            time.sleep(0.05)
        if not gone:
            self.reconnect_bad.append({"socket": name, "problem": "server still shows the device connected after 5 s"})
        run.notes["detach_ms_max"] = max(run.notes["detach_ms_max"], int((time.perf_counter() - t0) * 1000))
        hero = run.phones[name].seat if name in run.phones else None
        t1 = time.perf_counter()
        tok = run.phones[name].token if name in run.phones else run.remote.token
        w = self.open_ws(run, name, lan=True, auth={"token": tok}, kind=old.kind, hero=hero, after=old)
        ok = w.wait_first_view(10)
        rev, _, _ = self.db.play(run.pid)
        self.reconnect_ms.append((time.perf_counter() - t1) * 1000)
        bad = []
        if not ok:
            bad.append("no view after reconnect")
        else:
            if w.last_view["revision"] != rev:
                bad.append(f"view revision {w.last_view['revision']} != {rev}")
            if hero and (w.last_view.get("view") or {}).get("viewer") != hero:
                bad.append("viewer is not the phone's hero")
            if hero and (w.hello or {}).get("seat_id") != hero:
                bad.append(f"hello seat {(w.hello or {}).get('seat_id')} != {hero}")
        if bad:
            self.reconnect_bad.append({"socket": name, "problems": bad})

    def save_exit_resume(self, run, drv) -> None:
        """«Сохранить и завершить» -> «Выйти» -> continue from the save: the same state, every socket closed by the
        server and opened again."""
        rev, status, sj = self.db.play(run.pid)
        t0 = time.perf_counter()
        r = run.pc.post(f"{P}/{run.pid}/save-and-finish", json={"expected_revision": rev})
        self.save_ms.append((time.perf_counter() - t0) * 1000)
        if r.status_code != 200:
            self.resumes[f"save_refused:{r.json().get('error', {}).get('code')}"] += 1
            return
        self.resumes["saved"] += 1
        before = json.loads(sj)
        for w in run.sockets.values():          # everybody sees the finished status (forced push)
            with w.cond:
                w.cond.wait_for(lambda w=w: w.last_status == "finished" or w.closed is not None, 5)
        r = run.pc.post(f"{P}/{run.pid}/exit")
        if r.status_code != 200:
            self.resume_bad.append({"problem": f"exit {r.status_code}"})
        closed = {n: w.wait_closed(5) for n, w in run.sockets.items()}
        codes = Counter(str((w.closed or {}).get("code")) for w in run.sockets.values())
        self.resumes.update({f"ws_closed_code:{k}": v for k, v in codes.items()})
        if not all(closed.values()):
            self.resume_bad.append({"problem": "server left sockets open after exit",
                                    "open": [n for n, c in closed.items() if not c]})
        # a phone that still tries is refused, nothing changes
        seat = next(iter(run.phones))
        body = {"command_id": uuid.uuid4().hex, "type": "end_turn", "expected_revision": self.db.play(run.pid)[0],
                "payload": {"hero": seat}}
        self.send_probe(run, "after_exit", run.phones[seat].client, body)
        t1 = time.perf_counter()
        r = run.pc.post(f"{P}/{run.pid}/resume", json={})
        self.resume_ms.append((time.perf_counter() - t1) * 1000)
        if r.status_code != 200:
            self.resume_bad.append({"problem": f"resume {r.status_code} {r.text[:200]}"})
            raise RuntimeError("resume failed")
        rev2, status2, sj2 = self.db.play(run.pid)
        if json.loads(sj2) != before:
            self.resume_bad.append({"problem": "resumed state differs from the saved one",
                                    "diff": _first_diff(before, json.loads(sj2))})
        if status2 != "active":
            self.resume_bad.append({"problem": f"status after resume {status2}"})
        self.resumes["resumed"] += 1
        for name, old in list(run.sockets.items()):          # (the caller keeps the closed ones in run.old_ws)
            if name in run.phones:
                self.open_ws(run, name, lan=True, auth={"token": run.phones[name].token}, kind="hero", hero=name,
                             after=old)
            elif name == "remote":
                self.open_ws(run, name, lan=True, auth={"token": run.remote.token}, kind="remote", after=old)
            else:
                self.open_ws(run, name, lan=False, auth={"token": None, "as": name}, kind=old.kind, after=old)
        for name, w in run.sockets.items():
            if not w.wait_first_view(10) or w.last_view["revision"] != rev2:
                self.resume_bad.append({"problem": f"{name}: no current view after resume"})
        drv.reload()

    # ------------------------------------------------------------------ probes (counted apart)
    def send_probe(self, run, kind: str, client: httpx.Client, body: dict, expect: set[str] | None = None) -> None:
        rev0, status0, sj0 = self.db.play(run.pid)
        views0 = {n: w.views for n, w in run.sockets.items() if w.open}
        t0 = time.perf_counter()
        r = client.post(f"{P}/{run.pid}/commands", json=body)
        self.probe_ms.append((time.perf_counter() - t0) * 1000)
        try:
            j = r.json()
        except ValueError:
            j = {}
        if r.status_code == 200:
            code = "replayed" if j.get("replayed") else (j.get("status") if j.get("status") != "rejected"
                                                          else f"rejected:{(j.get('error') or {}).get('code')}")
        else:
            code = f"http_{r.status_code}:{(j.get('error') or {}).get('code') or (j.get('detail') and 'validation')}"
        self.probe[kind][code] += 1
        time.sleep(0.15)
        rev1, status1, sj1 = self.db.play(run.pid)
        views1 = {n: w.views for n, w in run.sockets.items() if w.open}
        bad = []
        if (rev1, sj1) != (rev0, sj0):
            bad.append(f"state changed (rev {rev0} -> {rev1})")
        pushed = {n: views1[n] - views0[n] for n in views0 if n in views1 and views1[n] != views0[n]}
        if pushed:
            bad.append(f"views pushed {pushed}")
        if expect is not None and code not in expect:
            bad.append(f"unexpected answer {code}")
        if kind == "duplicate" and j.get("revision") != rev0:
            bad.append("replay answered another revision")
        if bad:
            self.probe_bad.append({"kind": kind, "code": code, "problems": bad})

    def probes(self, run, drv) -> None:
        rev, _, sj = self.db.play(run.pid)
        st = json.loads(sj)
        seats = list(run.phones)
        active = (st.get("turn") or {}).get("active")
        rot = run.notes["probe_round"] % 4
        run.notes["probe_round"] += 1
        if run.last_body is not None:                          # same body, same command_id, same device
            self.send_probe(run, "duplicate", run.last_client, run.last_body, {"replayed"})
            reuse = dict(run.last_body, payload={"hero": run.last_body["payload"].get("hero"), "x": -77, "y": -77})
            self.send_probe(run, "command_id_reuse", run.last_client, reuse,
                            {"rejected:command_id_reused", "replayed"})
        s = seats[rot % len(seats)]
        cl = run.phones[s].client
        self.send_probe(run, "stale", cl, {"command_id": uuid.uuid4().hex, "type": "end_turn",
                                           "expected_revision": max(0, rev - 1), "payload": {"hero": s}},
                        {"http_409:stale_revision"})
        if rot == 0:
            self.send_probe(run, "unknown_type", cl, {"command_id": uuid.uuid4().hex, "type": "teleport_party",
                                                      "expected_revision": rev, "payload": {"hero": s}})
        elif rot == 1:
            self.send_probe(run, "malformed", cl, {"command_id": uuid.uuid4().hex, "type": "move",
                                                   "expected_revision": rev, "payload": {"hero": [s], "x": "a"}})
        elif rot == 2 and len(seats) > 1:
            other = seats[(rot + 1) % len(seats)]
            self.send_probe(run, "other_hero", cl, {"command_id": uuid.uuid4().hex, "type": "end_turn",
                                                    "expected_revision": rev, "payload": {"hero": other}},
                            {"http_403:forbidden"})
        else:
            idle = next((x for x in seats if x != active), None)
            if idle is not None:
                self.send_probe(run, "out_of_turn", run.phones[idle].client,
                                {"command_id": uuid.uuid4().hex, "type": "move", "expected_revision": rev,
                                 "payload": {"hero": idle, "x": 0, "y": 0}})
        self.send_probe(run, "no_body_bad_id", cl, {"command_id": "x", "type": "end_turn", "expected_revision": rev,
                                                    "payload": {"hero": s}}, {"http_422:validation", "http_422:None"})

    # ------------------------------------------------------------------ checks
    def check_server_log(self, run, drv) -> None:
        """Seq of every server log entry unique and contiguous; equal to the state's log_seq."""
        seqs = sorted(run.server_logs)
        st = drv.pt
        if seqs:
            if seqs != list(range(seqs[0], seqs[-1] + 1)):
                missing = sorted(set(range(seqs[0], seqs[-1] + 1)) - set(seqs))[:10]
                self.integrity["log_seq_gaps"].append({"pid": run.pid[:8], "missing": missing})
            if seqs[-1] != st.log_seq:
                self.integrity["log_seq_vs_state"].append({"pid": run.pid[:8], "last": seqs[-1], "state": st.log_seq})
        self.checked["quest_rewards"] += sum(run.rewards.values())
        for q, n in run.rewards.items():
            if n > 1:
                self.integrity["quest_rewarded_twice"].append({"pid": run.pid[:8], "quest": q, "times": n})

    def check_socket_logs(self, run, w: Ws) -> None:
        if w.dup_log:
            self.integrity["ws_log_entry_delivered_twice"].append({"pid": run.pid[:8], "socket": w.name,
                                                                   "n": w.dup_log})
        self.checked["ws_log_entries"] += len(w.log_seen)
        for s, key in w.log_seen.items():
            srv = run.server_logs.get(s)
            if srv is None:
                self.integrity["ws_log_entry_unknown_to_server"].append({"socket": w.name, "seq": s})
            elif json.loads(key) != srv:
                self.integrity["ws_log_entry_differs"].append({"socket": w.name, "seq": s})
            else:
                aud = srv.get("audience", "all")
                if w.kind == "hero" and aud not in ("all", f"hero:{w.hero}"):
                    self.integrity["ws_log_privacy"].append({"socket": w.name, "seq": s, "audience": aud})
                if w.kind == "display" and aud != "all":
                    self.integrity["ws_log_privacy"].append({"socket": w.name, "seq": s, "audience": aud})

    def _viewers(self, run, w: Ws) -> list[str]:
        """The audience a socket's views are filtered for (app.store.playthroughs.audience_for, as the soak plays):
        a phone its hero, the computer the GM in a GM game (else the shared table), display and GM remote the table."""
        if w.kind == "hero":
            return [f"hero:{w.hero}"]
        if w.kind == "gm":
            return ["gm"]
        return ["public"]

    def _lost(self, run, socks: list[Ws]) -> tuple[list[int], int]:
        """(lost seqs, expected count) over these sockets of one seat taken together: visible server entries after
        the first view's counter and up to the last view's counter that none of them delivered."""
        from app.game.engine import log_visible_any
        marks = [ls for w in socks for _, ls in w.marks if ls is not None]
        first = next((ls for _, ls in socks[0].marks if ls is not None), None) if socks else None
        if first is None or not marks:
            return [], 0
        last = marks[-1]
        viewers = self._viewers(run, socks[0])
        want = [s for s, e in run.server_logs.items() if first < s <= last
                and log_visible_any(e.get("audience", "all"), viewers)]
        seen = set().union(*(w.log_seen for w in socks))
        return sorted(s for s in want if s not in seen), len(want)

    def check_lost(self, run) -> None:
        """F09: entries never delivered, per socket and across a seat's reconnects — counted apart from duplicates."""
        chains: dict[str, list[Ws]] = defaultdict(list)
        for w in run.old_ws + list(run.sockets.values()):
            chains[w.name].append(w)
            lost, n = self._lost(run, [w])
            self.checked["ws_log_expected_per_socket"] += n
            self.checked["ws_log_lost_per_socket"] += len(lost)
            if not any(ls is not None for _, ls in w.marks) and w.marks:
                self.checked["ws_sockets_without_log_seq"] += 1
            if lost:
                self.integrity["ws_log_entry_lost"].append({"pid": run.pid[:8], "socket": w.name, "n": len(lost),
                                                            "first": lost[:5]})
        for name, socks in chains.items():
            socks.sort(key=lambda w: w.t_open)
            lost, n = self._lost(run, socks)
            self.checked["ws_log_expected_across_reconnects"] += n
            self.checked["ws_log_lost_across_reconnects"] += len(lost)
            if lost:
                self.integrity["ws_log_entry_lost_across_reconnects"].append(
                    {"pid": run.pid[:8], "socket": name, "sockets": len(socks), "n": len(lost), "first": lost[:5]})
        self.checked["ws_log_duplicates"] += sum(w.dup_log for socks in chains.values() for w in socks)

    def teardown(self, run) -> dict:
        """Everybody leaves: phones close their sockets and connections, then the computer. The server must show the
        devices offline and keep no ESTABLISHED socket."""
        out: dict[str, Any] = {}
        if run.pid:
            for w in run.old_ws + list(run.sockets.values()):
                self.check_socket_logs(run, w)
            self.check_lost(run)
        for name, w in run.sockets.items():
            if name not in ("pc", "display"):
                w.close()
        for ph in run.phones.values():
            ph.client.close()
        if run.remote is not None:
            run.remote.client.close()
        if run.pc is not None and run.pid:
            t0 = time.perf_counter()
            online = None
            while time.perf_counter() - t0 < 5:
                with contextlib.suppress(Exception):
                    d = run.pc.get(f"{P}/{run.pid}/devices").json()["devices"]
                    online = [x["id"] for x in d if x["connected"]]
                    if not online:
                        break
                time.sleep(0.1)
            out["devices_online_after_phones_left"] = len(online or [])
        for name in ("pc", "display"):
            if name in run.sockets:
                run.sockets[name].close()
        if run.pc is not None:
            run.pc.close()
        t0 = time.perf_counter()
        socks = {}
        while time.perf_counter() - t0 < 6:
            socks = self.server.sockets()
            if not any(k.endswith("ESTABLISHED") for k in socks):
                break
            time.sleep(0.25)
        out["client_open_ws_at_end"] = sum(1 for w in run.sockets.values() if w.open)
        out["server_sockets_at_end"] = socks
        out["server_established_at_end"] = sum(v for k, v in socks.items() if k.endswith("ESTABLISHED"))
        out["ws_sessions"] = run.notes.get("ws_opened", 0)
        return out


# ============================================================================ driver + agent over the network
def make_driver(soak: Soak, run, version):
    from app.game.dice import CounterRng
    from app.game.engine import build_context
    from app.game.state import LogEntry, Playthrough
    from game.campaign_driver import INSTALLERS, SYSTEM, Driver

    class NetDriver(Driver):
        """campaign_driver.Driver whose commands are POSTed by the device that owns the hero; the state for path-
        finding is the server's (read-only from the SQLite file)."""

        def __init__(self) -> None:          # no local game: the lobby started it on the server
            self.abilities = False
            self.ctx = build_context(version, SYSTEM, rng=CounterRng(), installers=INSTALLERS)
            self.logs: list[Any] = []
            self.commands = 0
            self.committed = 0
            self.gm_flip = 0
            self.reload()
            for (raw,) in soak.db.q("SELECT result_json FROM playthrough_commands WHERE playthrough_id=?", run.pid):
                res = json.loads(raw)
                if res.get("status") == "committed":       # the lobby's start: its log reaches the sockets too
                    for e in res.get("log") or []:
                        run.server_logs.setdefault(e.get("seq"), e)

        def reload(self) -> None:
            self.rev, self.status, sj = soak.db.play(run.pid)
            self.state = json.loads(sj)
            self.pt = Playthrough.model_validate(self.state)

        def route(self, cmd: dict) -> tuple[str, httpx.Client]:
            hero = cmd.get("hero")
            if hero is None and "session" in cmd:     # a dialogue answer: the speaking hero's own phone (D08)
                hero = (((self.state.get("world") or {}).get("dialogue") or {}).get("active") or {}).get("hero")
            if hero in run.phones:
                return hero, run.phones[hero].client
            if run.remote is not None and cmd["type"] == "ack":
                self.gm_flip += 1
                if self.gm_flip % 2:
                    return "remote", run.remote.client
            return "pc", run.pc

        def try_(self, cmd: dict):
            payload = {k: v for k, v in cmd.items() if k != "type"}
            body = {"command_id": uuid.uuid4().hex, "type": cmd["type"], "expected_revision": self.rev,
                    "payload": payload}
            who, client = self.route(cmd)
            t0 = time.perf_counter()
            r = client.post(f"{P}/{run.pid}/commands", json=body)
            dt = (time.perf_counter() - t0) * 1000
            self.commands += 1
            soak.commands[cmd["type"]] += 1
            soak.cmd_ms[cmd["type"]].append(dt)
            soak.cmd_ms["_all"].append(dt)
            try:
                res = r.json()
            except ValueError:
                res = {}
            status = res.get("status") if r.status_code == 200 else f"http_{r.status_code}"
            soak.cmd_status[f"{who if who in ('pc', 'remote') else 'phone'}:{status}"] += 1
            if status != "committed":
                err = res.get("error") or {}
                code = err.get("code") or status
                soak.rejections[f"{cmd['type']}:{code}"] += 1
                if r.status_code == 409:
                    soak.integrity["unexpected_stale_revision"].append({"cmd": cmd["type"], "rev": self.rev})
                    self.reload()
                return SimpleNamespace(ok=False, logs=[], rejection=SimpleNamespace(code=code,
                                       message=err.get("message", "")), state=self.pt)
            self.committed += 1
            prev = self.state
            self.reload()
            if self.rev != res["revision"]:
                soak.integrity["revision_mismatch"].append({"answer": res["revision"], "db": self.rev})
            full = (soak.db.result(run.pid, body["command_id"]) or {}).get("log") or []
            self.check_commit(prev, full, res.get("log") or [], who)
            # every live socket must get the view of this revision
            for name, w in list(run.sockets.items()):
                if not w.open:
                    continue
                ts = w.wait_rev(self.rev, 5)
                if ts is None:
                    soak.ws_missing[w.kind] += 1
                else:
                    soak.ws_ms[w.kind].append((ts - t0) * 1000)
            run.last_body, run.last_client = body, client
            logs = [LogEntry.model_validate(x) for x in full]
            self.logs.extend(logs)
            self.chaos()
            return SimpleNamespace(ok=True, logs=logs, rejection=None, state=self.pt)

        def check_commit(self, prev: dict, full: list[dict], visible: list[dict], who: str) -> None:
            soak.checked["server_log_entries"] += len(full)
            soak.checked["rest_log_entries"] += len(visible)
            for e in full:
                s = e["seq"]
                if s in run.server_logs:
                    soak.integrity["server_log_seq_repeated"].append({"pid": run.pid[:8], "seq": s})
                run.server_logs[s] = e
                if e["kind"] == "quest_rewarded":
                    run.rewards[(e.get("data") or {}).get("quest")] += 1
            for e in visible:                          # what the sender got is the server's entry, its audience
                if run.server_logs.get(e.get("seq")) != e:  # noqa: SIM102
                    soak.integrity["rest_log_entry_differs"].append({"seq": e.get("seq")})
                if who in run.phones and e.get("audience", "all") not in ("all", f"hero:{who}"):
                    soak.integrity["rest_log_privacy"].append({"seq": e.get("seq"), "audience": e.get("audience")})
            # inventory: what each hero carries changes exactly as the log says
            for h in self.state.get("heroes") or []:
                def bag(st):
                    ch = (st.get("characters") or {}).get(h) or {}
                    return Counter(list(ch.get("inventory") or []) + [v for v in (ch.get("equipped") or {}).values() if v])
                delta = bag(self.state)
                delta.subtract(bag(prev))
                said: Counter = Counter()
                for e in full:
                    d = e.get("data") or {}
                    if d.get("hero") != h:
                        continue
                    if e["kind"] in ITEM_IN:
                        said[d.get("item")] += 1
                        soak.checked["item_in_events"] += 1
                    elif e["kind"] in ITEM_OUT:
                        said[d.get("item")] -= int(d.get("count") or 1) if e["kind"] == "item_removed" else 1
                        soak.checked["item_out_events"] += 1
                soak.checked["inventory_reconciliations"] += 1
                diff = {k: v for k, v in delta.items() if v != said.get(k, 0)}
                diff.update({k: -v for k, v in said.items() if k not in delta and v})
                if diff:
                    soak.integrity["inventory_vs_log"].append({"pid": run.pid[:8], "rev": self.rev, "hero": h,
                                                               "diff": diff, "kinds": [e["kind"] for e in full][:20]})

        def chaos(self) -> None:
            n = self.committed
            a = soak.args
            if self.pt.outcome is not None:
                return
            if n % a.ws_drop_every == 0:
                names = [x for x in run.sockets if x in run.phones or x == "remote"]
                name = names[(n // a.ws_drop_every) % len(names)]
                soak.drop_and_reconnect(run, self, name, abrupt=(n // a.ws_drop_every) % 2 == 1)
            if n % a.probe_every == 0:
                soak.probes(run, self)
            if n % 7 == 0:
                for w in run.sockets.values():
                    w.ping()
            if n % a.resume_every == 0 or run.notes["resume_due"]:
                if self.pt.pending is None and (self.pt.pause is None or self.pt.pause.kind != "transition"):
                    run.notes["resume_due"] = 0
                    run.old_ws.extend(run.sockets.values())
                    soak.save_exit_resume(run, self)
                else:
                    run.notes["resume_due"] = 1

    return NetDriver()


def _soak_agent_cls():
    from tools.balance.agent import PartyAgent

    class SoakAgent(PartyAgent):
        def __init__(self, soak: Soak, run, *a, **k) -> None:
            self.soak, self.run = soak, run
            super().__init__(*a, **k)

        def view(self, h: str) -> dict:
            fresh = self._vkey != self.d.commands or h not in self._vcache
            v = super().view(h)
            if fresh:
                w = self.run.sockets.get(h)
                if w is None or not w.open or w.last_view is None:
                    self.soak.view_checks["phone_socket_down"] += 1
                elif w.last_view["revision"] != self.d.rev:
                    self.soak.view_checks["phone_view_other_revision"] += 1
                else:
                    mine, phone = strip_view(v), strip_view(w.last_view["view"])
                    if mine == phone:
                        self.soak.view_checks["identical"] += 1
                    else:
                        self.soak.view_checks["different"] += 1
                        if len(self.soak.view_diffs) < 20:
                            self.soak.view_diffs.append(_first_diff(mine, phone))
            return v

    return SoakAgent


SoakAgent: Any = None


# ============================================================================ report
def slope(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 2:
        return None
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return None if den == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


def server_log_problems(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    lines = text.splitlines()
    return {"lines": len(lines), "tracebacks": text.count("Traceback (most recent call last)"),
            "error_lines": sum(1 for l in lines if re.search(r"\bERROR\b", l)),
            "first_error": next((l for l in lines if "Traceback" in l or re.search(r"\bERROR\b", l)), None),
            "tail": lines[-15:]}


def mb(x: float | None) -> float | None:
    return None if x is None else round(x / 2 ** 20, 1)


def write_md(path: Path, rep: dict) -> None:
    L = []
    cov = rep["coverage"]
    L.append("# GPT-05 soak — real app, real sockets, shipped campaigns\n")
    L.append(f"Revision `{rep['env']['sha']}` (backend/app dirty files: {len(rep['env']['dirty_backend_app'])}), "
             f"{rep['env']['platform']}, Python {rep['env']['python']}. Wall time {rep['wall_minutes']} min, "
             f"{cov['rounds']} rounds, {cov['tables_played']} tables.\n")
    L.append("## Coverage (exact)\n")
    L.append(f"- tables: {cov['tables_by_kind']}; outcomes: {cov['outcomes']}")
    L.append(f"- agent commands: {cov['agent_commands']} ({cov['committed']} committed), by type: {cov['commands_by_type']}")
    L.append(f"- engine refusals of agent commands: {cov['agent_refusals']}")
    L.append(f"- WS sessions opened: {cov['ws_sessions']}; drops+reconnects: {cov['reconnects']}")
    L.append(f"- save -> exit -> resume: {cov['resumes']}")
    L.append(f"- probe commands (apart): {cov['probes_total']} — {cov['probes']}")
    L.append(f"- agent view == phone WS view: {cov['view_checks']}\n")
    L.append("## Latency\n")
    L.append("| what | n | p50 ms | p95 ms | max ms |\n|---|---|---|---|---|")
    for k, s in rep["latency"]["command_ms"].items():
        if s.get("n"):
            L.append(f"| command {k} | {s['n']} | {s['p50']} | {s['p95']} | {s['max']} |")
    for k, s in rep["latency"]["ws_view_ms"].items():
        if s.get("n"):
            L.append(f"| WS view to {k} (from POST start) | {s['n']} | {s['p50']} | {s['p95']} | {s['max']} |")
    for k in ("probe_ms", "reconnect_ms", "save_ms", "resume_ms"):
        s = rep["latency"][k]
        if s.get("n"):
            L.append(f"| {k[:-3]} | {s['n']} | {s['p50']} | {s['p95']} | {s['max']} |")
    L.append(f"\nWS views not received within 5 s: {rep['latency']['ws_missing']}\n")
    L.append("## Memory, sockets, database\n")
    m = rep["memory"]
    L.append(f"- server RSS: start {m['rss_start_mb']} MB, after round 1 {m['rss_round_mb'][0] if m['rss_round_mb'] else None} MB, "
             f"end {m['rss_end_mb']} MB, peak {m['rss_peak_mb']} MB; per round (after teardown) {m['rss_round_mb']} MB")
    L.append(f"- private bytes per round {m['private_round_mb']} MB; handles per round {m['handles_round']}")
    L.append(f"- trend from round 2 on: RSS {m['rss_slope_mb_per_round']} MB/round, private "
             f"{m['private_slope_mb_per_round']} MB/round, handles {m['handles_slope_per_round']}/round — {m['verdict']}")
    s = rep["sockets"]
    L.append(f"- after each table's clients closed: client-open WS {s['client_open_ws_after_tables']}, server "
             f"ESTABLISHED {s['server_established_after_tables']}, devices online {s['devices_online_after_tables']}; "
             f"at the very end server ESTABLISHED = {s['server_established_final']}")
    d = rep["db"]
    L.append(f"- DB/WAL before {d['before']}, after play {d['after_play']}, after clean shutdown {d['after_shutdown']}; "
             f"rows {d['rows_end']}")
    L.append("\n## Integrity\n")
    L.append(f"- looked at: {rep['integrity_checked']}")
    L.append(f"- problems: {rep['integrity_counts'] or 'none'}")
    ck = rep["integrity_checked"]
    L.append(f"- WS log (F09): per socket {ck.get('ws_log_lost_per_socket', 0)} lost of "
             f"{ck.get('ws_log_expected_per_socket', 0)} expected; across reconnects "
             f"{ck.get('ws_log_lost_across_reconnects', 0)} lost of {ck.get('ws_log_expected_across_reconnects', 0)}; "
             f"duplicates {ck.get('ws_log_duplicates', 0)}; sockets whose views had no log_seq "
             f"{ck.get('ws_sockets_without_log_seq', 0)}")
    L.append(f"- probe problems: {len(rep['probe_problems'])}; reconnect problems: {len(rep['reconnect_problems'])}; "
             f"resume problems: {len(rep['resume_problems'])}")
    L.append(f"- server log: {rep['server_log']['tracebacks']} tracebacks, {rep['server_log']['error_lines']} ERROR lines; "
             f"shutdown {rep['shutdown']}")
    L.append("\n## Tables\n")
    L.append("| round | campaign | mode | party | outcome | rounds | commands | resumes | s | server ESTABLISHED after |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in rep["runs"]:
        L.append(f"| {r['round']} | {r['campaign']} | {r['mode']} | {'+'.join(r['party'])} | "
                 f"{r.get('outcome') or r.get('unfinished') or ('ERROR' if r.get('error') else '?')} | {r.get('rounds')} | "
                 f"{r.get('commands')} | {r.get('resumes', 0)} | {r.get('seconds')} | {r.get('server_established_at_end')} |")
    L.append("\nLimits: one table at a time (a home game is one table); phones are emulated clients on this computer "
             "over loopback (no Wi-Fi, no firewall); the auto-player plays faster than people, so the wall time is "
             "shorter than the play-equivalent (rounds of the shipped campaigns are given above).")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


# ============================================================================ main
def main() -> None:
    global SoakAgent
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(ROOT / "test-results" / "rework" / "soak"))
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--max-minutes", type=float, default=40.0, help="no new table starts after this")
    ap.add_argument("--tables", default="", help="subset, e.g. witches:no_gm,shadow_kingdom:gm")
    ap.add_argument("--budget", type=int, default=3000, help="hero turns per table (PartyAgent budget)")
    ap.add_argument("--ws-drop-every", type=int, default=41)
    ap.add_argument("--probe-every", type=int, default=29)
    ap.add_argument("--resume-every", type=int, default=173)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    SoakAgent = _soak_agent_cls()

    owner = Path(os.environ.get("LOCALAPPDATA", "~")).expanduser() / "Tablebound"
    tmp = Path(tempfile.mkdtemp(prefix="tb_soak_"))
    data = tmp / "data"
    assert owner.resolve() not in [data.resolve(), *data.resolve().parents], "refusing the owner's data folder"
    tables = TABLES
    if args.tables:
        want = {tuple(x.split(":")) for x in args.tables.split(",")}
        tables = tuple(t for t in TABLES if (t[0], t[1]) in want)

    t_all = time.perf_counter()
    server = Server(data, out / "p05_server.log")
    rep: dict[str, Any] = {"env": env_info(), "data_dir": "<tempfile>", "args": vars(args) | {"out": "<out>"},
                           "tables": [list(t[:2]) + ["+".join(t[2])] for t in tables]}
    sampler = None
    soak = None
    try:
        rep["startup_s"] = round(server.wait_ready(), 2)
        r = httpx.post(server.base + "/api/lan", json={"enabled": True}, timeout=30)
        assert r.status_code == 200 and r.json().get("enabled"), r.text
        sampler = Sampler(server)
        sampler.start()
        soak = Soak(args, server, sampler)
        rep["db_before"] = file_sizes(data)
        sampler.mark("before")
        round_marks = []
        for rnd in range(1, args.rounds + 1):
            if (time.perf_counter() - t_all) / 60 > args.max_minutes:
                rep["stopped_by_time_before_round"] = rnd
                break
            for cid, mode, party in tables:
                if (time.perf_counter() - t_all) / 60 > args.max_minutes:
                    break
                sampler.phase = f"r{rnd}:{cid}:{mode}"
                n_res0 = soak.resumes["resumed"]
                n_rec0 = sum(soak.reconnects.values())
                one = soak.run_table(rnd, cid, mode, party)
                one["resumes"] = soak.resumes["resumed"] - n_res0
                one["reconnects"] = sum(soak.reconnects.values()) - n_rec0
                soak.runs.append(one)
                print(json.dumps({k: one.get(k) for k in ("round", "campaign", "mode", "outcome", "unfinished",
                                                          "rounds", "commands", "resumes", "reconnects", "seconds",
                                                          "server_established_at_end", "error")},
                                 ensure_ascii=False), flush=True)
            time.sleep(2)
            round_marks.append(sampler.mark(f"after_round_{rnd}", round=rnd))
        rep["db_after_play"] = file_sizes(data)
        rep["rows_end"] = soak.db.counts()
        final_socks = server.sockets()
        rep["server_sockets_final"] = final_socks
    except Exception:
        rep["fatal"] = traceback.format_exc()
        traceback.print_exc()
    finally:
        if sampler is not None:
            sampler.stop_ev.set()
            sampler.join(5)
        rep["shutdown"] = server.stop()
        rep["db_after_shutdown"] = file_sizes(data)

    rep["wall_minutes"] = round((time.perf_counter() - t_all) / 60, 1)
    rep["server_log"] = server_log_problems(out / "p05_server.log")
    if soak is not None:
        runs = soak.runs
        rm = [m for m in sampler.marks if m.get("label", "").startswith("after_round_")] if sampler else []
        rss = [m.get("rss") for m in rm]
        prv = [m.get("private") for m in rm]
        hnd = [m.get("handles") for m in rm]
        xs = list(range(2, len(rm) + 1))
        sl_rss = slope(xs, [x / 2 ** 20 for x in rss[1:]]) if len(rm) > 2 else None
        sl_prv = slope(xs, [x / 2 ** 20 for x in prv[1:]]) if len(rm) > 2 else None
        sl_h = slope(xs, hnd[1:]) if len(rm) > 2 else None
        if sl_rss is None:
            verdict = "too few rounds for a trend"
        elif (sl_prv or 0) < 2.0 and (sl_h or 0) < 5:
            verdict = "no growth trend (private < 2 MB/round, handles < 5/round)"
        else:
            verdict = "GROWTH — investigate"
        all_samples = sampler.samples if sampler else []
        rep["memory"] = {
            "rss_start_mb": mb((sampler.marks[0] if sampler and sampler.marks else {}).get("rss")),
            "rss_end_mb": mb(rss[-1]) if rss else None,
            "rss_peak_mb": mb(max((s.get("peak_rss") or 0) for s in all_samples)) if all_samples else None,
            "rss_round_mb": [mb(x) for x in rss], "private_round_mb": [mb(x) for x in prv], "handles_round": hnd,
            "rss_slope_mb_per_round": None if sl_rss is None else round(sl_rss, 2),
            "private_slope_mb_per_round": None if sl_prv is None else round(sl_prv, 2),
            "handles_slope_per_round": None if sl_h is None else round(sl_h, 2), "verdict": verdict}
        rep["latency"] = {"command_ms": {k: stats(v) for k, v in sorted(soak.cmd_ms.items())},
                          "ws_view_ms": {k: stats(v) for k, v in sorted(soak.ws_ms.items())},
                          "ws_missing": dict(soak.ws_missing), "probe_ms": stats(soak.probe_ms),
                          "reconnect_ms": stats(soak.reconnect_ms), "save_ms": stats(soak.save_ms),
                          "resume_ms": stats(soak.resume_ms)}
        rep["coverage"] = {
            "rounds": len({r["round"] for r in runs}), "tables_played": len(runs),
            "tables_by_kind": dict(Counter(f"{r['campaign']}:{r['mode']}" for r in runs)),
            "outcomes": dict(Counter(str(r.get("outcome") or r.get("unfinished") or ("error" if r.get("error") else "?"))
                                     for r in runs)),
            "campaign_rounds_played": sum(r.get("rounds") or 0 for r in runs),
            "agent_commands": sum(soak.commands.values()), "committed": sum(r.get("committed") or 0 for r in runs),
            "commands_by_type": dict(soak.commands.most_common()), "command_status": dict(soak.cmd_status),
            "agent_refusals": dict(soak.rejections.most_common()),
            "ws_sessions": sum(r.get("ws_sessions") or 0 for r in runs), "reconnects": dict(soak.reconnects),
            "resumes": dict(soak.resumes), "probes": {k: dict(v) for k, v in soak.probe.items()},
            "probes_total": sum(sum(v.values()) for v in soak.probe.values()), "view_checks": dict(soak.view_checks)}
        rep["sockets"] = {
            "client_open_ws_after_tables": sum(r.get("client_open_ws_at_end") or 0 for r in runs),
            "server_established_after_tables": [r.get("server_established_at_end") for r in runs],
            "devices_online_after_tables": [r.get("devices_online_after_phones_left") for r in runs],
            "server_established_final": sum(v for k, v in (rep.get("server_sockets_final") or {}).items()
                                            if k.endswith("ESTABLISHED"))}
        rep["db"] = {"before": rep.get("db_before"), "after_play": rep.get("db_after_play"),
                     "after_shutdown": rep.get("db_after_shutdown"), "rows_end": rep.get("rows_end")}
        rep["integrity"] = {k: v[:30] for k, v in soak.integrity.items()}
        rep["integrity_counts"] = {k: len(v) for k, v in soak.integrity.items() if v}
        rep["integrity_checked"] = dict(soak.checked)
        rep["probe_problems"] = soak.probe_bad[:50]
        rep["reconnect_problems"] = soak.reconnect_bad[:50]
        rep["resume_problems"] = soak.resume_bad[:50]
        rep["view_diffs"] = soak.view_diffs
        rep["runs"] = runs
        rep["round_marks"] = sampler.marks if sampler else []
        rep["samples"] = all_samples
    write_json(out / "p05_soak.json", rep)
    if soak is not None:
        write_md(out / "p05_soak.md", rep)
    with contextlib.suppress(Exception):
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({k: rep.get(k) for k in ("wall_minutes", "coverage", "memory", "sockets", "integrity_counts",
                                              "server_log", "shutdown")}, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
