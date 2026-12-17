"""The desktop backend stops in bounded time even if a client connection is reset (P0, A11).

On Python 3.14 / Windows proactor a client RST can make `socket.shutdown()` raise
ConnectionResetError inside `asyncio.proactor_events._call_connection_lost`; the transport is then
never detached from its `asyncio.Server`, and without `timeout_graceful_shutdown` uvicorn waits in
`server.wait_closed()` forever: `Backend.stop()` gives up after 15 s and the lifespan shutdown
(LAN stop, engine dispose / WAL checkpoint) never runs.

Each case starts the REAL `desktop/launcher.py` `Backend` in a separate Python process on a data
folder in tmp_path (loopback, free port), keeps a real HTTP keep-alive connection and a real
WebSocket open, commits a command, then stops the backend the way the launcher does. The `inject`
case reproduces the reset by making the next server-side `socket.shutdown()` raise WinError 10054
once (fault injection in the child process only; the natural race is not reproduced here).
"""

import json
import os
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
STOP_BOUND_S = 8.0  # graceful shutdown timeout + lifespan, well under Backend.stop()'s 15 s join

CHILD = textwrap.dedent(r"""
    import http.client, importlib.util, json, os, socket, struct, sys, time, urllib.request, uuid
    from pathlib import Path

    repo, scenario = Path(sys.argv[1]), sys.argv[2]
    sys.argv = ["launcher.py"]  # the launcher parses its own command line at import
    spec = importlib.util.spec_from_file_location("tb_launcher", repo / "desktop" / "launcher.py")
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)

    from sqlalchemy.engine import Engine

    out = {"scenario": scenario, "lan_stop": False, "dispose": 0, "errors": []}
    _dispose = Engine.dispose

    def dispose_spy(self, *a, **kw):
        out["dispose"] += 1
        return _dispose(self, *a, **kw)

    Engine.dispose = dispose_spy

    backend = launcher.Backend()
    app = backend.server.config.app
    _lan_stop = app.state.lan.stop

    async def lan_stop_spy():
        out["lan_stop"] = True
        await _lan_stop()

    app.state.lan.stop = lan_stop_spy
    out["loop"] = backend.server.config.loop
    if scenario == "inject":
        # the injected fault lives in the PROACTOR's _call_connection_lost; the launcher now runs the selector
        # loop on Windows (D-PKG-1), so force the proactor here to keep proving the bounded-stop guard on it
        backend.server.config.loop = "asyncio"
    backend.start()
    port = out["port"] = backend.port

    # a real keep-alive HTTP connection (stays open) that commits a command
    http_conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    http_conn.request("GET", "/api/active")
    sid = json.loads(http_conn.getresponse().read())["session_id"]
    command_id = uuid.uuid4().hex
    body = json.dumps({"command_id": command_id, "type": "test_pattern.set", "payload": {"on": True}})
    http_conn.request("POST", f"/api/sessions/{sid}/commands", body=body,
                      headers={"Content-Type": "application/json"})
    res = json.loads(http_conn.getresponse().read())
    out.update(session_id=sid, command_id=command_id, command_status=res.get("status"))

    # a real WebSocket client, like the projector window
    from websockets.sync.client import connect
    ws = connect(f"ws://127.0.0.1:{port}/ws/sessions/{sid}?role=display", open_timeout=10)
    out["ws_hello"] = json.loads(ws.recv(timeout=10)).get("type")

    def rst(send=None):
        c = socket.create_connection(("127.0.0.1", port))
        if send:
            c.sendall(send)
            try:
                c.recv(1)
            except OSError:
                pass
        c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
        c.close()  # RST instead of FIN

    if scenario == "rst":  # real client resets: idle, and right after a request
        for _ in range(10):
            rst()
        for _ in range(10):
            rst(b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
    elif scenario == "storm":  # D-PKG-1: a burst of resets must not close the listening socket
        for i in range(40):  # connect, (send a request,) reset at once without reading: the packaging repro
            c = socket.create_connection(("127.0.0.1", port), timeout=2)
            if i % 2:
                c.sendall(b"GET /api/v2/catalog HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
            c.close()
        time.sleep(0.3)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
                out["health_after_storm"] = r.status
        except OSError as e:
            out["health_after_storm"] = repr(e)
    elif scenario == "inject":  # the next server-side shutdown() fails like line 165 in the log
        orig = socket.socket.shutdown
        state = {"armed": True}

        def flaky(self, how):
            if state["armed"]:
                state["armed"] = False
                raise ConnectionResetError(10054, "injected reset during _call_connection_lost")
            return orig(self, how)

        socket.socket.shutdown = flaky
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
                r.read()
            end = time.monotonic() + 3
            while state["armed"] and time.monotonic() < end:
                time.sleep(0.05)
        finally:
            socket.socket.shutdown = orig
        out["injected"] = not state["armed"]
    time.sleep(0.3)
    try:  # asyncio.Server internals, read only
        out["asyncio_clients_before_stop"] = sum(len(s._clients or ()) for s in backend.server.servers)
    except Exception as e:
        out["errors"].append(repr(e))

    t0 = time.perf_counter()
    out["stopped"] = backend.stop()  # exactly what the launcher does when the window closes
    out["t_shutdown_s"] = round(time.perf_counter() - t0, 3)
    out["thread_alive"] = backend.thread.is_alive()
    out["port_released"] = launcher.port_free(port)
    wal = launcher.DATA_DIR / "tablebound2.db-wal"
    out["wal_bytes"] = wal.stat().st_size if wal.exists() else 0
    for c in (ws, http_conn):
        try:
            c.close()
        except Exception as e:
            out["errors"].append(repr(e))
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)  # like the launcher: a hung backend thread must not keep the process alive
""")


def _run(tmp_path: Path, scenario: str) -> tuple[dict, Path]:
    data = tmp_path / "data"
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    env = dict(os.environ, TABLETOP_DATA_DIR=str(data), PYTHONUTF8="1")
    p = subprocess.run([sys.executable, str(script), str(REPO), scenario], env=env, capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line, f"child failed (exit {p.returncode})\nstdout:\n{p.stdout}\nstderr:\n{p.stderr[-4000:]}"
    return json.loads(line[7:]), data


def _check_db(data: Path, res: dict) -> None:
    assert not (data / "tabletop.db").exists(), "the app created a prototype database"
    db = sqlite3.connect(data / "tablebound2.db")  # reopening replays a WAL left behind, if any
    try:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT count(*) FROM table_sessions WHERE id = ?", (res["session_id"],)).fetchone()[0] == 1
        row = db.execute("SELECT type FROM table_commands WHERE session_id = ? AND command_id = ?",
                         (res["session_id"], res["command_id"])).fetchone()
        assert row == ("test_pattern.set",), "a command committed before the stop is lost"
    finally:
        db.close()


@pytest.mark.parametrize("scenario", ["clean", "rst", "storm", "inject"])
def test_backend_stops_bounded_with_open_clients(tmp_path, scenario):
    res, data = _run(tmp_path, scenario)
    print(json.dumps(res))
    assert res["command_status"] == "committed" and res["ws_hello"] == "hello"
    if scenario == "inject":
        assert res["injected"], "the fault was not injected"
    if scenario == "storm":
        assert res["health_after_storm"] == 200, f"backend stopped accepting after client resets: {res}"
    assert res["stopped"] and not res["thread_alive"], f"backend thread still running: {res}"
    assert res["t_shutdown_s"] < STOP_BOUND_S, res
    assert res["port_released"], res
    assert res["lan_stop"] and res["dispose"] >= 1, f"lifespan shutdown did not run: {res}"
    _check_db(data, res)
