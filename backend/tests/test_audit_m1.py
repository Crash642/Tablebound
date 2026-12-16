"""Regression tests for the external M1 audit (2026-12-15), defects А-01…А-10.

Each test reproduces the audited scenario; they failed on revision 2879351 and pass
after the fixes. Since ADR-0012 they run on the projection table session (format-2 store); the
story/event (А-02) and fog (А-07) defects went away with those prototype features. Frontend-only defects (А-01, А-04, А-06, А-10) are covered in
frontend/tests/audit.test.ts and e2e.
"""

import asyncio
import hashlib
import io
import json
import threading

import httpx
import pytest
from PIL import Image
from starlette.websockets import WebSocketDisconnect

from app.main import create_app
from app.realtime.hub import Conn
from app.services import assets
from app.storage.db import AssetRow, CommandRow, DeviceRow
from conftest import cmd


# --- А-03: revocation runs on the event loop ---------------------------------------------

class _FakeWS:
    def __init__(self):
        self.closed: int | None = None
        self.sent: list = []

    async def send_json(self, msg):
        self.sent.append(msg)

    async def close(self, code=1000):
        self.closed = code


def test_revoke_is_thread_safe_under_asyncio_debug(tmp_path):
    """The audit's probe, through the real HTTP route: an attached remote connection with a
    waiting sender task, then DELETE /api/remote/devices/{id}. In debug mode asyncio raises
    RuntimeError if the hub queue is touched from a worker thread."""
    app = create_app(tmp_path)
    code, _ = app.state.auth.create_pairing("remote")
    device_id, _ = app.state.auth.pair(code, "Телефон")

    async def main():
        hub = app.state.hub
        ws = _FakeWS()
        conn = Conn(ws=ws, role="remote", session_id="x", device_id=device_id)
        await hub.attach(conn)
        await asyncio.sleep(0.01)
        assert not conn.sender.done()
        transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 50000))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c:
            r = await c.delete(f"/api/remote/devices/{device_id}")
        assert r.status_code == 200
        for _ in range(50):
            if ws.closed is not None:
                break
            await asyncio.sleep(0.01)
        assert ws.closed == 4401
        await hub.detach(conn)

    asyncio.run(main(), debug=True)


def test_revoke_drops_queued_private_messages():
    """A revoked client must not receive what was queued for it before the revocation."""
    from app.realtime.hub import Hub

    async def main():
        hub = Hub()
        ws = _FakeWS()
        conn = Conn(ws=ws, role="remote", session_id="s", device_id="d1")
        hub.conns.add(conn)  # no sender yet: messages pile up in the queue
        hub.send(conn, {"type": "dice", "secret": True})
        hub.revoke_device("d1")
        assert conn not in hub.conns  # no further broadcasts
        conn.sender = asyncio.create_task(hub._drain(conn))
        await asyncio.wait_for(conn.sender, 1)
        assert ws.sent == [] and ws.closed == 4401

    asyncio.run(main())


def test_ws_attach_after_revocation_is_refused(app, api, lan_client, paired):
    """Token checked, then revoked before the connection attaches: no access afterwards."""
    _, device_id, token = paired
    auth = app.state.auth
    real_resolve = auth.resolve

    def resolve_then_revoke(t):
        p = real_resolve(t)
        auth.revoke(device_id)  # the GM revokes in the window between check and attach
        return p

    auth.resolve = resolve_then_revoke
    try:
        with lan_client.websocket_connect(f"/ws/sessions/{api.sid}?role=remote") as ws:
            ws.send_json({"type": "auth", "token": token})
            with pytest.raises(WebSocketDisconnect) as e:
                while True:
                    m = ws.receive_json()
                    assert m["type"] != "state", "a revoked device received a snapshot"
            assert e.value.code == 4401
    finally:
        auth.resolve = real_resolve


# --- А-05: a stored result goes only to its initiator --------------------------------------

def test_replay_of_foreign_command_id_reveals_nothing(api, lan_client, paired):
    h, _, _ = paired
    base = f"/api/sessions/{api.sid}"
    c = cmd("projection.save_profile", {"name": "Гостиная"})
    first = api.c.post(f"{base}/commands", json=c).json()
    assert first["status"] == "committed" and first["data"]["profile_id"]
    stolen = lan_client.post(f"{base}/commands", json=c, headers=h).json()
    assert stolen["status"] == "rejected" and stolen["error"]["code"] == "command_id_reused"
    assert not stolen.get("data") and first["data"]["profile_id"] not in json.dumps(stolen)
    again = api.c.post(f"{base}/commands", json=c).json()  # the initiator's retry still works
    assert again == first
    assert len(api.c.get("/api/projection-profiles").json()["profiles"]) == 1  # applied once


def test_replay_by_other_device_refused(app, api, lan_client, paired):
    h1, _, _ = paired
    code, _ = app.state.auth.create_pairing("remote")
    t2 = lan_client.post("/api/remote/pair", json={"code": code}).json()["token"]
    h2 = {"Authorization": f"Bearer {t2}"}
    base = f"/api/sessions/{api.sid}"
    c = cmd("blackout.set", {"on": False})
    assert lan_client.post(f"{base}/commands", json=c, headers=h1).json()["status"] == "committed"
    r = lan_client.post(f"{base}/commands", json=c, headers=h2).json()
    assert r["status"] == "rejected" and r["error"]["code"] == "command_id_reused" and not r.get("data")


def test_replay_of_gm_only_command_by_remote_is_forbidden_without_result(api, lan_client, paired):
    h, _, _ = paired
    base = f"/api/sessions/{api.sid}"
    c = cmd("projection.save_profile", {"name": "Тайный профиль"})
    first = api.c.post(f"{base}/commands", json=c).json()
    assert first["status"] == "committed"
    r = lan_client.post(f"{base}/commands", json=c, headers=h).json()
    assert r["status"] == "rejected" and first["data"]["profile_id"] not in json.dumps(r)


def test_legacy_command_without_hash_is_not_replayed(app, api):
    """M0 rows carry no payload hash/initiator: their stored result is never handed out."""
    base = f"/api/sessions/{api.sid}"
    c = cmd("blackout.set", {"on": True})
    with app.state.service._sm() as db:
        db.add(CommandRow(session_id=api.sid, command_id=c["command_id"], type="blackout.set", revision=1,
                          result_json=json.dumps({"command_id": c["command_id"], "status": "committed", "revision": 1,
                                                  "data": {"secret": "old"}}),
                          created_at="2026-01-01T00:00:00", payload_hash=None, initiator=None))
        db.commit()
    r = api.c.post(f"{base}/commands", json=c).json()
    assert r["status"] == "rejected" and r["error"]["code"] == "command_id_reused" and "old" not in json.dumps(r)


# --- А-08: one-time pairing codes under concurrency ---------------------------------------

@pytest.mark.parametrize("n", [2, 10, 24])
def test_pairing_code_consumed_exactly_once_under_concurrency(app, n):
    auth = app.state.auth
    code, _ = auth.create_pairing("remote")
    barrier = threading.Barrier(n)
    results, errors = [], []

    def worker():
        barrier.wait()
        try:
            results.append(auth.pair(code, "Телефон"))
        except Exception as e:  # a 500 in the HTTP route
            errors.append(repr(e))

    threads = [threading.Thread(target=worker) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert sum(r is not None for r in results) == 1
    with app.state.service._sm() as db:
        assert db.query(DeviceRow).count() == 1


def test_expired_or_used_code_never_pairs(app, monkeypatch):
    auth = app.state.auth
    code, _ = auth.create_pairing("remote")
    assert auth.pair(code, "a") is not None
    assert auth.pair(code, "b") is None
    from app.services import auth as auth_mod
    monkeypatch.setattr(auth_mod, "PAIR_TTL", -1)
    code2, _ = auth.create_pairing("remote")
    assert auth.pair(code2, "c") is None


# --- А-09: concurrent upload of the same map ------------------------------------------------

def _png_bytes(w=64, h=48):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (90, 30, 20)).save(buf, format="PNG")
    return buf.getvalue()


def test_concurrent_store_of_same_file(app, tmp_path):
    data = _png_bytes()
    sha = hashlib.sha256(data).hexdigest()
    adir = tmp_path / "assets-race"
    sm = app.state.service._sm
    n = 16
    barrier = threading.Barrier(n)
    ids, errors = [], []

    def worker():
        barrier.wait()
        try:
            ids.append(assets.store(sm, adir, "map.png", data).id)
        except Exception as e:
            errors.append(repr(e))

    threads = [threading.Thread(target=worker) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and set(ids) == {sha}
    files = sorted(p.name for p in adir.iterdir())
    assert files == [f"{sha}.png"]  # one file, no temp leftovers
    assert hashlib.sha256((adir / files[0]).read_bytes()).hexdigest() == sha
    with sm() as db:
        assert db.query(AssetRow).filter(AssetRow.id == sha).count() == 1


def test_store_repairs_missing_file_for_existing_row(app, tmp_path):
    data = _png_bytes(10, 10)
    adir = tmp_path / "assets-repair"
    sm = app.state.service._sm
    row = assets.store(sm, adir, "a.png", data)
    (adir / row.rel_path).unlink()  # e.g. a crash after the metadata insert
    again = assets.store(sm, adir, "a.png", data)
    assert again.id == row.id and (adir / row.rel_path).read_bytes() == data
