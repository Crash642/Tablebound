"""Regression tests for the external M1 audit (2026-12-15), defects А-01…А-10.

Each test reproduces the audited scenario; they failed on revision 2879351 and pass
after the fixes. Frontend-only defects (А-01, А-04, А-06, А-10) are covered in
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

from app.domain import fog
from app.main import create_app
from app.realtime.hub import Conn
from app.services import assets
from app.storage.db import AssetRow, CommandRow, DeviceRow
from conftest import cmd


# --- helpers -----------------------------------------------------------------------------

def _story_with_hidden_event(api):
    """Two stages; entering `b-two` runs a hidden (non-remote) and a public event."""
    crypt = api.scene_by_name("Склеп")["id"]
    api.ok("scene.publish", {"scene_id": crypt})
    beats = [{"id": "b-one", "name": "Первый", "next": ["b-two"]},
             {"id": "b-two", "name": "Второй", "on_enter": ["ev-hidden", "ev-public"]}]
    events = [
        {"id": "ev-hidden", "name": "Тайная улика", "remote": False, "actions": [{"type": "flag.set", "name": "clue", "value": True}]},
        {"id": "ev-public", "name": "Открытое событие", "actions": [{"type": "flag.set", "name": "door", "value": True}]},
        {"id": "ev-hidden-manual", "name": "Секретный люк", "remote": False, "actions": [{"type": "flag.set", "name": "hatch", "value": True}]},
    ]
    api.ok("story.configure", {"beats": beats, "events": events})
    api.ok("story.advance", {"from_beat_id": None, "to_beat_id": "b-one"})
    api.ok("blackout.set", {"on": False})  # the demo starts blacked out; "on" is the test marker


def _drain_until_blackout(ws):
    """Collect messages until the marker state (blackout on) arrives."""
    seen = []
    while True:
        m = ws.receive_json()
        seen.append(m)
        if m.get("type") == "state" and m["state"].get("blackout") is True:
            return seen


# --- А-02: hidden events never reach the remote -------------------------------------------

def test_hidden_event_never_reaches_remote_live_channel(api, lan_client, paired):
    h, _, token = paired
    _story_with_hidden_event(api)
    base = f"/api/sessions/{api.sid}"
    with lan_client.websocket_connect(f"/ws/sessions/{api.sid}?role=remote") as ws:
        ws.send_json({"type": "auth", "token": token})
        ws.receive_json(), ws.receive_json()  # hello, snapshot
        api.ok("event.trigger", {"event_id": "ev-hidden-manual"})  # GM, manually
        # the remote advances the stage: on_enter runs one hidden and one public event
        r = lan_client.post(f"{base}/commands", headers=h,
                            json=cmd("story.advance", {"from_beat_id": "b-one", "to_beat_id": "b-two"})).json()
        assert r["status"] == "committed"
        api.ok("blackout.set", {"on": True})  # marker
        seen = _drain_until_blackout(ws)
    blob = json.dumps(seen, ensure_ascii=False) + json.dumps(r, ensure_ascii=False)
    for secret in ("ev-hidden", "Тайная улика", "Секретный люк"):
        assert secret not in blob, secret
    lives = [m for m in seen if m.get("type") == "event_executed"]
    assert [m["event_id"] for m in lives] == ["ev-public"]  # the public consequence still arrives
    # executions returned to the remote list only what it may see
    assert len(r["data"]["executions"]) == 1
    gm_log = json.dumps(api.c.get(f"{base}/events/log").json(), ensure_ascii=False)
    assert "ev-hidden" in gm_log and "ev-hidden-manual" in gm_log  # the GM keeps the full record


def test_gm_still_receives_hidden_event_live(api, client):
    _story_with_hidden_event(api)
    with client.websocket_connect(f"/ws/sessions/{api.sid}?role=gm") as ws:
        ws.receive_json(), ws.receive_json()
        api.ok("event.trigger", {"event_id": "ev-hidden-manual"})
        api.ok("blackout.set", {"on": True})
        seen = _drain_until_blackout(ws)
    assert any(m.get("type") == "event_executed" and m["event_id"] == "ev-hidden-manual" for m in seen)


def test_display_never_receives_story_live_messages(api, client):
    _story_with_hidden_event(api)
    with client.websocket_connect(f"/ws/sessions/{api.sid}?role=display") as ws:
        ws.receive_json(), ws.receive_json()
        api.ok("story.advance", {"from_beat_id": "b-one", "to_beat_id": "b-two"})
        api.ok("blackout.set", {"on": True})
        seen = _drain_until_blackout(ws)
    assert not [m for m in seen if m.get("type") == "event_executed"]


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
    c = cmd("dice.roll", {"sides": 20, "count": 3, "visibility": "secret"})
    first = api.c.post(f"{base}/commands", json=c).json()
    assert first["status"] == "committed"
    stolen = lan_client.post(f"{base}/commands", json=c, headers=h).json()
    assert stolen["status"] == "rejected" and stolen["error"]["code"] == "command_id_reused"
    assert "data" not in stolen or not stolen["data"]
    assert json.dumps(first["data"]["roll"]["values"]) not in json.dumps(stolen)
    again = api.c.post(f"{base}/commands", json=c).json()  # the initiator's retry still works
    assert again == first
    rolls = api.c.get(f"{base}/dice").json()["rolls"]
    assert sum(1 for r in rolls if r["id"] == first["data"]["roll"]["id"]) == 1


def test_replay_by_other_device_refused(app, api, lan_client, paired):
    h1, _, _ = paired
    code, _ = app.state.auth.create_pairing("remote")
    t2 = lan_client.post("/api/remote/pair", json={"code": code}).json()["token"]
    h2 = {"Authorization": f"Bearer {t2}"}
    base = f"/api/sessions/{api.sid}"
    c = cmd("dice.roll", {"sides": 6, "count": 2, "visibility": "secret"})
    assert lan_client.post(f"{base}/commands", json=c, headers=h1).json()["status"] == "committed"
    r = lan_client.post(f"{base}/commands", json=c, headers=h2).json()
    assert r["status"] == "rejected" and r["error"]["code"] == "command_id_reused" and not r.get("data")


def test_replay_of_gm_only_command_by_remote_is_forbidden_without_result(api, lan_client, paired):
    h, _, _ = paired
    base = f"/api/sessions/{api.sid}"
    c = cmd("scene.create", {"name": "Тайная сцена", "demo": "ruins"})
    first = api.c.post(f"{base}/commands", json=c).json()
    assert first["status"] == "committed"
    r = lan_client.post(f"{base}/commands", json=c, headers=h).json()
    assert r["status"] == "rejected" and first["data"]["scene_id"] not in json.dumps(r)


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


# --- А-07: tiny fog rectangles ------------------------------------------------------------

@pytest.mark.parametrize("x,y,w,h", [(10, 10, 1, 1), (10.3, 10.7, 0.2, 0.4), (11999, 7999, 1, 1),
                                     (-50, -50, 49, 49), (12500, 100, 10, 10), (-5, -5, 20000, 20000)])
def test_fog_rect_never_raises_on_large_map(x, y, w, h):
    png = fog.new_mask(12000, 8000)
    out = fog.rect(png, 12000, 8000, "reveal", x, y, w, h)
    inside = x + w > 0 and y + h > 0 and x < 12000 and y < 8000
    if inside:
        cx, cy = min(max(x + w / 2, 0), 11999), min(max(y + h / 2, 0), 7999)
        assert fog.revealed_at(out, 12000, 8000, cx, cy)  # a non-empty intersection changes >= 1 mask px
    else:
        assert out == png  # fully outside: nothing changes


def test_fog_rect_rejects_non_finite():
    png = fog.new_mask(100, 100)
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValueError):
            fog.rect(png, 100, 100, "reveal", bad, 0, 1, 1)


def test_tiny_fog_rect_and_region_via_api(api):
    crypt = api.scene_by_name("Склеп")  # 2100 px wide: mask scale < 1
    rev = crypt["fog"]["rev"]
    api.ok("fog.rect", {"scene_id": crypt["id"], "mode": "reveal", "x_map_px": 10, "y_map_px": 10,
                        "w_map_px": 1, "h_map_px": 1})
    rid = api.ok("region.create", {"scene_id": crypt["id"], "region": {
        "name": "Точка", "x_map_px": 500.2, "y_map_px": 500.2, "w_map_px": 0.5, "h_map_px": 0.5}})["data"]["region_id"]
    api.ok("fog.region", {"scene_id": crypt["id"], "region_id": rid, "mode": "reveal"})
    assert api.scene_by_name("Склеп")["fog"]["rev"] == rev + 2


def test_fog_rect_non_finite_payload_rejected(api):
    crypt = api.scene_by_name("Склеп")["id"]
    raw = ('{"command_id": "%s", "type": "fog.rect", "payload": {"scene_id": "%s", "mode": "reveal",'
           ' "x_map_px": NaN, "y_map_px": 0, "w_map_px": 1, "h_map_px": 1}}') % ("n" * 16, crypt)
    r = api.c.post(f"{api.base}/commands", content=raw, headers={"Content-Type": "application/json"})
    assert r.status_code in (200, 422)
    if r.status_code == 200:
        assert r.json()["status"] == "rejected"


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
