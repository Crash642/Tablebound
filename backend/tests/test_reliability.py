"""§3.1 concurrency & reliability: atomicity, idempotency, ordering, reconnect, no replays."""

import threading
import uuid

from sqlalchemy import func, select

from app.domain.dice import seeded_rng
from app.services.commands import GM, CommandIn, CommandService, Rejected, Spec
from app.services.handlers import HANDLERS, SceneRef, _scene
from app.domain import fog
from app.storage.db import CommandRow, EventExecutionRow, FogMaskRow
from tests.conftest import cmd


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
    c = cmd("dice.roll", {"sides": 20, "count": 3})
    results = []
    _parallel(12, lambda i: results.append(api.c.post(f"{api.base}/commands", json=c).json()))
    assert len({r["revision"] for r in results}) == 1 and api.state()["revision"] == start + 1
    assert len({tuple(r["data"]["roll"]["values"]) for r in results}) == 1  # one server-side roll
    hist = api.c.get(f"{api.base}/dice").json()["rolls"]
    assert len(hist) == 1


def test_same_command_id_different_payload_rejected(api):
    c = cmd("blackout.set", {"on": False})
    assert api.c.post(f"{api.base}/commands", json=c).json()["status"] == "committed"
    rev = api.state()["revision"]
    evil = dict(c, payload={"on": True})
    r = api.c.post(f"{api.base}/commands", json=evil).json()
    assert r["status"] == "rejected" and r["error"]["code"] == "command_id_reused"
    assert api.state()["blackout"] is False and api.state()["revision"] == rev
    # the original command still replays its original result
    assert api.c.post(f"{api.base}/commands", json=c).json()["status"] == "committed"
    evil_type = dict(c, type="test_pattern.set")
    assert api.c.post(f"{api.base}/commands", json=evil_type).json()["error"]["code"] == "command_id_reused"


def test_rejected_command_retry_returns_same_rejection(api):
    c = cmd("scene.publish", {"scene_id": "nope"})
    r1 = api.c.post(f"{api.base}/commands", json=c).json()
    r2 = api.c.post(f"{api.base}/commands", json=c).json()
    assert r1 == r2 and r1["status"] == "rejected"


def test_handler_failure_rolls_back_side_writes(app, client):
    """A command that writes a fog mask and then fails must leave no trace (atomicity)."""
    service: CommandService = app.state.service
    sid = client.get("/api/active").json()["session_id"]

    def half_then_fail(ctx, s, p):
        sc = _scene(s, p.scene_id)
        ctx.fog_commit(sc, fog.new_mask(sc.map_w_px, sc.map_h_px, revealed=True))
        raise Rejected("boom", "fails after a side write")

    failing = CommandService(service._sm, HANDLERS | {"test.fail": Spec(SceneRef, half_then_fail)}, seeded_rng(1))
    st = service.load(sid)
    scene = next(iter(st.scenes.values()))
    with service._sm() as db:
        masks_before = db.scalar(select(func.count()).select_from(FogMaskRow))
    res, after, changed, live = failing.apply(
        sid, CommandIn(command_id=uuid.uuid4().hex, type="test.fail", payload={"scene_id": scene.id}), GM)
    assert res.status == "rejected" and not changed and not live
    assert service.load(sid) == st
    with service._sm() as db:
        assert db.scalar(select(func.count()).select_from(FogMaskRow)) == masks_before
        assert db.get(CommandRow, (sid, res.command_id)) is not None  # the rejection itself is recorded


def test_composite_event_is_atomic_and_one_shot(api):
    crypt = api.scene_by_name("Склеп")
    api.ok("scene.publish", {"scene_id": crypt["id"]})
    r = api.ok("event.trigger", {"event_id": "ev-passage"})
    v = api.state()["scenes"][crypt["id"]]["fog"]["version"]
    again = api.post("event.trigger", {"event_id": "ev-passage"})
    assert again["error"]["code"] == "already_executed"
    assert api.state()["scenes"][crypt["id"]]["fog"]["version"] == v
    log = api.c.get(f"{api.base}/events/log").json()["executions"]
    assert [e["execution_id"] for e in log if e["event_id"] == "ev-passage"] == [r["data"]["execution_id"]]


def test_event_unavailable_on_wrong_scene_or_stage(api):
    assert api.post("event.trigger", {"event_id": "ev-passage"})["error"]["code"] == "not_available"  # not published
    api.ok("scene.publish", {"scene_id": api.scene_by_name("Склеп")["id"]})
    assert api.post("event.trigger", {"event_id": "ev-sarcophagus"})["error"]["code"] == "not_available"  # wrong beat
    assert api.post("event.trigger", {"event_id": "ghost"})["error"]["code"] == "unknown_event"


def test_story_stage_entry_runs_once_and_stale_tap_rejected(app, api):
    crypt = api.scene_by_name("Склеп")["id"]
    api.ok("scene.publish", {"scene_id": crypt})
    keeper = next(t for t in api.state()["scenes"][crypt]["tokens"].values() if t["label"] == "Хранитель")
    assert keeper["hidden"] is True
    r = api.ok("story.advance", {"from_beat_id": "b-enter", "to_beat_id": "b-keeper"})
    assert len(r["data"]["executions"]) == 1
    assert api.state()["scenes"][crypt]["tokens"][keeper["id"]]["hidden"] is False
    stale = api.post("story.advance", {"from_beat_id": "b-enter", "to_beat_id": "b-keeper"})
    assert stale["error"]["code"] == "wrong_stage"
    # GM jumps back and re-enters: the one-shot on_enter consequence is not repeated
    api.ok("story.advance", {"from_beat_id": "b-keeper", "to_beat_id": "b-enter", "force": True})
    again = api.ok("story.advance", {"from_beat_id": "b-enter", "to_beat_id": "b-keeper"})
    assert again["data"]["executions"] == []
    with app.state.service._sm() as db:
        n = db.scalar(select(func.count()).select_from(EventExecutionRow)
                      .where(EventExecutionRow.definition_id == "ev-keeper"))
    assert n == 1


def test_event_can_never_lift_blackout(api):
    s = api.state()
    bad_event = {"id": "ev-light", "name": "Свет", "actions": [{"type": "blackout.off"}]}
    r = api.post("story.configure", {"beats": s["story"]["beats"], "events": s["events"] + [bad_event]})
    assert r["status"] == "rejected"
    api.ok("blackout.set", {"on": False})
    api.ok("scene.publish", {"scene_id": api.scene_by_name("Склеп")["id"]})
    api.ok("event.trigger", {"event_id": "ev-collapse"})
    assert api.public()["blackout"] is True and api.public()["scene"] is None


def test_ws_receives_revisions_in_order_under_concurrency(api):
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=gm") as ws:
        assert ws.receive_json()["type"] == "hello"
        first = ws.receive_json()
        assert first["type"] == "state"
        _parallel(20, lambda i: api.ok("test_pattern.set", {"on": i % 2 == 0}))
        revs = []
        while len(revs) < 20:
            m = ws.receive_json()
            if m["type"] == "state":
                revs.append(m["state"]["revision"])
        assert revs == list(range(first["state"]["revision"] + 1, first["state"]["revision"] + 21))


def test_reconnect_gets_snapshot_and_no_replayed_dice(api):
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=gm") as ws:
        ws.receive_json(), ws.receive_json()
        c = cmd("dice.roll", {"sides": 6, "count": 2})
        api.c.post(f"{api.base}/commands", json=c)
        msgs = [nxt(ws), nxt(ws)]
        assert [m["type"] for m in msgs] == ["state", "dice"]
    # while disconnected: more changes + a retry of the old roll
    api.ok("test_pattern.set", {"on": True})
    api.c.post(f"{api.base}/commands", json=c)
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=gm") as ws:
        assert ws.receive_json()["type"] == "hello"
        snap = ws.receive_json()
        assert snap["type"] == "state" and snap["state"]["test_pattern"] is True
        assert snap["state"]["revision"] == api.state()["revision"]
        assert "roll" not in str(snap["state"].get("dice"))  # snapshot carries settings, never rolls
        api.ok("blackout.set", {"on": True})
        assert nxt(ws)["type"] == "state"  # next message is the new change, not a replayed roll


def test_retry_of_roll_emits_no_second_animation(api):
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=gm") as ws:
        ws.receive_json(), ws.receive_json()
        c = cmd("dice.roll", {"sides": 20, "count": 1})
        r1 = api.c.post(f"{api.base}/commands", json=c).json()
        assert [nxt(ws)["type"], nxt(ws)["type"]] == ["state", "dice"]
        r2 = api.c.post(f"{api.base}/commands", json=c).json()
        assert r1 == r2
        api.ok("test_pattern.set", {"on": True})
        assert nxt(ws)["type"] == "state"


def test_event_during_blackout_then_explicit_lift(api):  # AC-20
    crypt = api.scene_by_name("Склеп")["id"]
    api.ok("scene.publish", {"scene_id": crypt})  # blackout is on from the start
    v = api.state()["scenes"][crypt]["fog"]["rev"]
    api.ok("event.trigger", {"event_id": "ev-passage"})
    assert api.public()["blackout"] is True and api.public()["scene"] is None  # the event did not lift it
    api.ok("blackout.set", {"on": False})
    pub = api.public()
    assert pub["scene"]["id"] == crypt and pub["scene"]["fog"]["rev"] > v  # the allowed scene with the reveal applied


def test_public_2d6_plus_3(api):  # AC-22
    for _ in range(30):
        r = api.ok("dice.roll", {"sides": 6, "count": 2, "modifier": 3})["data"]["roll"]
        assert len(r["values"]) == 2 and all(1 <= v <= 6 for v in r["values"]) and 5 <= r["total"] <= 15
        assert r["total"] == sum(r["values"]) + 3
