"""Projection table session (kept infrastructure, ADR-0012): calibration / blackout / test pattern for
/display and Settings → Projector. Ported from the M0/M1 API and reliability tests: idempotency, revision
conflicts, atomic rollback, ordered WS delivery, reconnect snapshots, restart persistence, profiles."""

import threading
import uuid

from pydantic import BaseModel

from app.main import create_app
from app.services import hardware
from app.services.commands import GM, CommandIn, CommandService, Rejected, Spec
from app.services.handlers import HANDLERS
from app.storage.db import CommandRow, ProjectionProfileRow
from tests.conftest import Api, LoopbackClient, cmd


def nxt(ws):
    """Next message that is not the GM-only display list."""
    while (m := ws.receive_json())["type"] == "displays":
        pass
    return m


def _parallel(n, fn):
    errors, threads = [], []

    def run(i):
        try:
            fn(i)
        except Exception as e:  # noqa: BLE001 - collected and asserted below
            errors.append(e)

    for i in range(n):
        threads.append(threading.Thread(target=run, args=(i,)))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors


def test_health_and_fresh_table_session(client, data_dir):
    assert client.get("/api/health").json()["status"] == "ok"
    a = Api(client)
    s = a.state()
    assert s["blackout"] is True and s["test_pattern"] is False and s["revision"] == 0
    assert set(s) == {"name", "revision", "blackout", "test_pattern", "projection"}
    assert sorted(p.name for p in data_dir.iterdir() if p.suffix == ".db") == ["tablebound2.db"]


def test_retry_same_command_id_applies_once(api):  # AC-12
    c = cmd("blackout.set", {"on": False})
    r1 = api.c.post(f"{api.base}/commands", json=c).json()
    r2 = api.c.post(f"{api.base}/commands", json=c).json()
    assert r1 == r2 and r1["status"] == "committed"
    assert api.state()["revision"] == r1["revision"]


def test_revision_conflict_returns_snapshot(api):  # AC-12
    rev = api.state()["revision"]
    api.ok("test_pattern.set", {"on": True})
    r = api.c.post(f"{api.base}/commands", json=cmd("blackout.set", {"on": False}, expected_revision=rev))
    assert r.status_code == 409
    assert r.json()["state"]["test_pattern"] is True and r.json()["state"]["blackout"] is True


def test_bad_quad_rejected_profile_untouched(api):  # AC-05
    before = api.state()["projection"]
    bad = dict(before, corners_px=[{"x": 100, "y": 50}, {"x": 1820, "y": 50}, {"x": 100, "y": 1030}, {"x": 1820, "y": 1030}])
    bad.pop("physically_verified", None)
    r = api.post("projection.set", bad)
    assert r["status"] == "rejected" and r["error"]["code"] == "quad_self_intersecting"
    assert api.state()["projection"] == before


def test_invalid_payload_rejected_without_write(api):
    rev = api.state()["revision"]
    r = api.post("blackout.set", {"on": "maybe", "extra": 1})
    assert r["status"] == "rejected" and r["error"]["code"] == "invalid_payload"
    assert api.state()["revision"] == rev


def test_unknown_and_removed_commands_and_session(api):
    """The prototype world editor is gone from normal play: its commands are unknown, never a silent success."""
    for t in ("nope.nothing", "scene.create", "token.create", "fog.paint", "region.create", "story.configure",
              "event.trigger", "dice.roll", "adv.start", "save.quick", "save.slot", "campaign.rename"):
        assert api.post(t, {})["error"]["code"] == "unknown_command", t
    r = api.c.post("/api/sessions/missing/commands", json=cmd("blackout.set", {"on": True}))
    assert r.status_code == 404


def test_state_survives_restart(data_dir):  # AC-11, AC-21
    with LoopbackClient(create_app(data_dir)) as c:
        a = Api(c)
        a.ok("blackout.set", {"on": False})
        a.ok("test_pattern.set", {"on": True})
        a.ok("projection.mark_verified", {"verified": True})
        before = a.state()
    with LoopbackClient(create_app(data_dir)) as c:
        assert Api(c).state() == before


def test_display_ws_gets_public_dto_only_and_blackout(api):  # AC-02
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=display") as ws:
        assert ws.receive_json()["type"] == "hello"
        msg = ws.receive_json()
        assert msg["role"] == "display"
        assert set(msg["state"]) == {"revision", "blackout", "test_pattern", "projection"}
        api.ok("test_pattern.set", {"on": True})
        assert ws.receive_json()["state"]["test_pattern"] is False  # dark table: no test pattern either
        api.ok("blackout.set", {"on": False})
        upd = ws.receive_json()
        assert upd["state"]["test_pattern"] is True and upd["state"]["blackout"] is False


def test_projection_profiles_and_verified_flag(api):
    """Calibration lives in hardware profiles (G0.3): an edit changes the active profile itself, "save"
    makes a named copy active, "load" switches the active profile."""
    api.ok("projection.mark_verified", {"verified": True})  # the built-in default becomes a stored row
    assert api.state()["projection"]["physically_verified"] is True
    pid = api.ok("projection.save_profile", {"name": "Гостиная"})["data"]["profile_id"]
    p = api.state()["projection"]
    assert p["id"] == pid and p["physically_verified"] is True
    p.pop("physically_verified")
    p["corners_px"][0]["x"] += 10
    api.ok("projection.set", p)
    assert api.state()["projection"]["physically_verified"] is False  # geometry changed -> needs re-check
    body = api.c.get("/api/projection-profiles").json()
    by = {x["id"]: x for x in body["profiles"]}
    assert body["active"] == pid and set(by) == {"default", pid}
    assert by[pid]["corners_px"][0]["x"] == p["corners_px"][0]["x"] and by[pid]["physically_verified"] is False
    api.ok("projection.load_profile", {"profile_id": "default"})
    s = api.state()["projection"]
    assert s["id"] == "default" and s["corners_px"][0]["x"] == p["corners_px"][0]["x"] - 10 and s["physically_verified"]
    assert api.post("projection.load_profile", {"profile_id": "ghost"})["error"]["code"] == "unknown_profile"


def test_explicit_profile_becomes_default_and_survives_restart(data_dir):
    """U12: the chosen calibration is kept after a restart (explicit choice -> global default)."""
    with LoopbackClient(create_app(data_dir)) as c:
        a = Api(c)
        pid = a.ok("projection.save_profile", {"name": "Стол в гостиной"})["data"]["profile_id"]
        assert c.get("/api/settings").json()["hardware"]["default_profile_id"] == pid
    with LoopbackClient(create_app(data_dir)) as c:
        assert Api(c).state()["projection"]["id"] == pid
        assert c.get("/api/projection-profiles").json()["active"] == pid


def test_concurrent_commands_all_applied_with_unique_revisions(api):
    start = api.state()["revision"]
    results = []
    _parallel(24, lambda i: results.append(api.post("test_pattern.set", {"on": i % 2 == 0})))
    revs = sorted(r["revision"] for r in results)
    assert all(r["status"] == "committed" for r in results)
    assert revs == list(range(start + 1, start + 25))  # no lost update, no duplicate revision
    assert api.state()["revision"] == start + 24


def test_concurrent_retries_of_one_command_apply_once(api):
    start = api.state()["revision"]
    c = cmd("blackout.set", {"on": False})
    results = []
    _parallel(12, lambda i: results.append(api.c.post(f"{api.base}/commands", json=c).json()))
    assert len({r["revision"] for r in results}) == 1 and api.state()["revision"] == start + 1


def test_same_command_id_different_payload_rejected(api):
    c = cmd("blackout.set", {"on": False})
    assert api.c.post(f"{api.base}/commands", json=c).json()["status"] == "committed"
    rev = api.state()["revision"]
    evil = dict(c, payload={"on": True})
    r = api.c.post(f"{api.base}/commands", json=evil).json()
    assert r["status"] == "rejected" and r["error"]["code"] == "command_id_reused"
    assert api.state()["blackout"] is False and api.state()["revision"] == rev
    assert api.c.post(f"{api.base}/commands", json=c).json()["status"] == "committed"  # original replays
    evil_type = dict(c, type="test_pattern.set")
    assert api.c.post(f"{api.base}/commands", json=evil_type).json()["error"]["code"] == "command_id_reused"


def test_rejected_command_retry_returns_same_rejection(api):
    c = cmd("projection.load_profile", {"profile_id": "nope"})
    r1 = api.c.post(f"{api.base}/commands", json=c).json()
    r2 = api.c.post(f"{api.base}/commands", json=c).json()
    assert r1 == r2 and r1["status"] == "rejected"


class _Any(BaseModel):
    pass


def test_handler_failure_rolls_back_side_writes(app, client):
    """A command that writes a profile row and then fails must leave no trace (atomicity)."""
    service: CommandService = app.state.service
    sid = client.get("/api/active").json()["session_id"]

    def half_then_fail(ctx, s, p):
        hardware.store(ctx.db, s.projection.model_copy(update={"id": "half", "name": "half"}))
        ctx.db.flush()
        raise Rejected("boom", "fails after a side write")

    failing = CommandService(service._sm, HANDLERS | {"test.fail": Spec(_Any, half_then_fail)})
    st = service.load(sid)
    res, after, changed = failing.apply(sid, CommandIn(command_id=uuid.uuid4().hex, type="test.fail"), GM)
    assert res.status == "rejected" and not changed
    assert service.load(sid) == st
    with service._sm() as db:
        assert db.get(ProjectionProfileRow, "half") is None
        assert db.get(CommandRow, (sid, res.command_id)) is not None  # the rejection itself is recorded


def test_snapshot_written_with_projector_dice_settings_still_loads(app, client):
    """Format step: table-session snapshots written before 2026-12-18 carry the removed `dice` settings."""
    import json

    from app.storage.db import SessionRow
    service: CommandService = app.state.service
    sid = client.get("/api/active").json()["session_id"]
    with service._sm() as db:
        row = db.get(SessionRow, sid)
        row.state_json = json.dumps(json.loads(row.state_json) | {"dice": {"animate": True, "duration_s": 8}})
        db.commit()
    st = service.load(sid)
    assert st.blackout is True and "dice" not in st.model_dump()
    r = client.post(f"/api/sessions/{sid}/commands", json=cmd("blackout.set", {"on": False})).json()
    assert r["status"] == "committed"
    with service._sm() as db:
        assert "dice" not in json.loads(db.get(SessionRow, sid).state_json)


def test_ws_receives_revisions_in_order_under_concurrency(api):
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=gm") as ws:
        assert ws.receive_json()["type"] == "hello"
        first = nxt(ws)
        assert first["type"] == "state"
        _parallel(20, lambda i: api.ok("test_pattern.set", {"on": i % 2 == 0}))
        revs = []
        while len(revs) < 20:
            m = ws.receive_json()
            if m["type"] == "state":
                revs.append(m["state"]["revision"])
        assert revs == list(range(first["state"]["revision"] + 1, first["state"]["revision"] + 21))


def test_reconnect_gets_snapshot(api):
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=gm") as ws:
        ws.receive_json(), nxt(ws)
    api.ok("test_pattern.set", {"on": True})  # while disconnected
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=gm") as ws:
        assert ws.receive_json()["type"] == "hello"
        snap = nxt(ws)
        assert snap["type"] == "state" and snap["state"]["test_pattern"] is True
        assert snap["state"]["revision"] == api.state()["revision"]
        api.ok("blackout.set", {"on": False})
        assert nxt(ws)["type"] == "state"


def test_removed_prototype_routes_are_gone(client):
    for method, path in (("get", "/api/campaigns"), ("get", "/api/adventures"), ("get", "/api/sessions/main/saves"),
                         ("get", "/api/sessions/main/adventure/saves"), ("get", "/api/sessions/main/player-state"),
                         ("get", "/api/tablesets"), ("get", "/api/authoring/scenarios"),
                         ("post", "/api/generator/preview"), ("post", "/api/ai/draft"), ("get", "/api/library/packs"),
                         ("get", "/api/sessions/main/dice"), ("get", "/api/sessions/main/events/log"),
                         ("get", "/api/sessions/main/scenes/x/fog.png"), ("get", "/api/sessions/main/remote-state"),
                         ("post", "/api/remote/invitations"), ("post", "/api/remote/pair"), ("get", "/api/remote/me"),
                         ("get", "/api/remote/devices")):
        r = getattr(client, method)(path)
        assert r.status_code in (404, 405), (path, r.status_code)
