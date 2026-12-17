"""Audit-2 P1: privacy belongs to the whole conversation. After a secret answer makes the dialogue private, an
ORDINARY later answer with a check and a later answer with a reward stay the owner's own: the other hero and the
table never get the check (stat, modifier, difficulty, faces, total, success) nor the cause of the reward — in the
engine log, the views, REST, WebSocket, the journal (chronicle) and after a reconnect; digital and physical dice.
Visible world consequences (the heal) still reach everyone, neutrally."""

from __future__ import annotations

import json
import uuid

import pytest

from app.game.engine import Actor
from app.game.views import hero_view, public_view
from app.store.campaigns import Campaigns
from app.store.playthroughs import Audience, visible_log

from .conftest import P

wf = pytest.importorskip("game.world_factory")

ANN = Actor.player("ann")
SECRET_TEXT = "Lean in and name the brotherhood"
PROBE_TEXT = "Ask about the patrol shifts"
REWARD_TEXT = "Accept the hidden flask"
DLG = {"id": "dlg.gate", "kind": "dialogue", "name": "Gate", "universal": True, "start": "n1", "nodes": [
    {"id": "n1", "speaker": "Guard", "text": "Halt.", "options": [
        {"id": "bye", "text": "Goodbye"},
        {"id": "whisper", "text": SECRET_TEXT, "condition": {"quest_active": "q.motive"}, "next": "n2"}]},
    {"id": "n2", "speaker": "Guard", "text": "So you are one of us.", "options": [
        {"id": "probe", "text": PROBE_TEXT, "check": {"stat": "intellect", "difficulty": "normal"}, "next": "n3"}]},
    {"id": "n3", "speaker": "Guard", "text": "Take this.", "options": [
        {"id": "privileged_reward", "text": REWARD_TEXT, "ops": [{"op": "heal", "amount": 2, "target": "self"}]}]},
]}
MOTIVE = wf.quest("q.motive", "flag", flag="never", secret=True, activation="initial")
DEFS = [DLG, MOTIVE, wf.npc("npc.guard", ["dlg.gate"])]
SECRETS = ("whisper", SECRET_TEXT, "probe", PROBE_TEXT, "privileged_reward", REWARD_TEXT, "So you are one of us",
           "Take this", "q.motive")      # the dialogue id itself is public: it started as a public talk


def world():
    return wf.make_world([wf.scene(placements=[{"id": "g", "ref": "npc.guard", "cell": {"x": 2, "y": 2}}])],
                         extra_defs=DEFS, quests=[{"quest": "q.motive", "assigned_to": "hero_slot", "hero_slot": 0}])


def leaks(blob) -> list[str]:
    text = json.dumps(blob, ensure_ascii=False)
    return [s for s in SECRETS if s in text]


def checks_of(blob) -> list[dict]:
    """Every check entry anywhere in a log list, view, frame or response (journal/chronicle included)."""
    found = []
    if isinstance(blob, dict):
        if blob.get("kind") in ("check", "check_pending") and "data" in blob:
            found.append(blob)
        for v in blob.values():
            found += checks_of(v)
    elif isinstance(blob, list):
        for v in blob:
            found += checks_of(v)
    return found


def assert_private(raw_logs, owner="ann", other="bob"):
    other_log = visible_log(raw_logs, Audience("heroes", (other,)))
    table_log = visible_log(raw_logs, Audience("public"))
    for log in (other_log, table_log):
        assert leaks(log) == []
        assert checks_of(log) == []                                    # no stat/modifier/target/faces/total/success
        for e in log:
            if e["kind"] != "dialogue_started":
                assert not ({"cause", "source", "option", "node"} & set(e["data"])), e
    heals = [e for e in table_log if e["kind"] == "heal"]
    assert heals, "the visible consequence still reaches the table"
    own = visible_log(raw_logs, Audience("heroes", (owner,)))
    assert checks_of(own) and "privileged_reward" in json.dumps(own)
    return other_log


# ---------------------------------------------------------------- engine level (digital and physical)

@pytest.mark.parametrize("dice_mode", ["digital", "physical"])
def test_multi_step_private_dialogue_keeps_check_and_reward_private(dice_mode):
    from game.world_factory import hero, start
    from tests.game.world_factory import must
    from app.game.dice import ScriptedRng
    pt, ctx, _ = start(world(), [hero("ann"), hero("bob")], dice_mode=dice_mode, rng=ScriptedRng([6, 6]))
    pt.characters["ann"].hp -= 3
    logs = []
    for cmd in ({"type": "dialogue_start", "hero": "ann", "npc": "s1.g"},
                {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "whisper"},
                {"type": "dialogue_choose", "session": "dlg-1", "step": 1, "option": "probe"}):
        pt, out = must(pt, ctx, cmd, ANN)
        logs += out.logs
    if dice_mode == "physical":
        assert pt.pending is not None and pt.pending.context.get("private") == "ann"
        assert hero_view(pt, ctx, "bob", logs)["pending"] == {"check": pt.pending.id, "hero": "ann", "private": True}
        assert public_view(pt, ctx, logs)["pending"] == {"check": pt.pending.id, "hero": "ann", "private": True}
        assert hero_view(pt, ctx, "ann", logs)["my_pending"]["stat"] == "intellect"
        pt, out = must(pt, ctx, {"type": "roll", "hero": "ann", "check_id": pt.pending.id, "faces": [6, 6]}, ANN)
        logs += out.logs
    assert pt.world["dialogue"]["active"]["node"] == "n3"
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 2, "option": "privileged_reward"}, ANN)
    logs += out.logs
    raw = [e.model_dump(mode="json") for e in logs]
    assert_private(raw)
    # views and the journal (chronicle) carry nothing of it either
    for v in (hero_view(pt, ctx, "bob", logs), public_view(pt, ctx, logs)):
        assert leaks(v) == []
    assert leaks(pt.chronicle and [c for c in pt.chronicle if c["audience"] in ("all", "others:ann")]) == []
    assert pt.characters["ann"].hp == pt.characters["ann"].max_hp - 1        # the reward really happened


def test_a_personal_conversation_started_private_keeps_its_checks_private():
    """The same holds for a conversation started private (no secret answer needed)."""
    from game.world_factory import hero, start
    from tests.game.world_factory import must
    pt, ctx, _ = start(world(), [hero("ann"), hero("bob")], dice_mode="physical")
    logs = []
    pt, out = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.g", "private": True}, ANN)
    logs += out.logs
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "whisper"}, ANN)
    logs += out.logs
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 1, "option": "probe"}, ANN)
    logs += out.logs
    assert pt.pending.context.get("private") == "ann"
    pt, out = must(pt, ctx, {"type": "roll", "hero": "ann", "check_id": pt.pending.id, "faces": [1, 1]}, ANN)
    logs += out.logs
    raw = [e.model_dump(mode="json") for e in logs]
    assert checks_of(visible_log(raw, Audience("heroes", ("bob",)))) == []
    assert leaks(visible_log(raw, Audience("public"))) == []


# ---------------------------------------------------------------- the whole server: REST, WebSocket, reconnect

def _publish_world(svc):
    cv = json.loads(world().model_dump_json())
    cv["campaign_id"] = "camp.world"
    with svc.store.sm() as db:
        Campaigns(svc.store).store_version(db, cv)
        db.commit()


def _recv(ws, type_):
    for _ in range(30):
        m = ws.receive_json()
        if m["type"] == type_:
            return m
    raise AssertionError(type_)


@pytest.mark.parametrize("dice_mode", ["digital", "physical"])
def test_private_dialogue_over_rest_websocket_and_reconnect(env, dice_mode):
    _publish_world(env.svc)
    pid = env.lobby("no_gm", cid="camp.world", hero_count=2, dice_mode=dice_mode)
    devs = []
    for i in range(2):
        h, d, t = env.device(pid)
        env.seat(pid, h, f"h{i + 1}")
        devs.append((h, t))
    env.start(pid)
    env.write_state(pid, lambda st: st["characters"]["h1"].__setitem__("hp", st["characters"]["h1"]["hp"] - 3))
    (h1, t1), (h2, t2) = devs
    npc = next(cid for cid in env.state(pid)["characters"] if cid.endswith(".g"))

    def send(type_, **payload):
        r = env.cmd(env.lan, pid, type_, headers=h1, **payload)
        assert r.status_code == 200 and r.json()["status"] == "committed", r.text
        return r.json()

    ws_cm = env.lan.websocket_connect(f"/ws/v2/playthroughs/{pid}")
    ws = ws_cm.__enter__()
    frames = []
    try:
        ws.send_json({"type": "auth", "token": t2})
        _recv(ws, "view")
        send("dialogue_start", hero="h1", npc=npc)
        frames.append(_recv(ws, "view"))
        sid = env.state(pid)["world"]["dialogue"]["active"]["id"]
        send("dialogue_choose", session=sid, step=0, option="whisper")
        frames.append(_recv(ws, "view"))
        send("dialogue_choose", session=sid, step=1, option="probe")
        frames.append(_recv(ws, "view"))
        st = env.state(pid)
        if dice_mode == "physical":
            assert frames[-1]["view"]["pending"] == {"check": st["pending"]["id"], "hero": "h1", "private": True}
            send("roll", hero="h1", check_id=st["pending"]["id"], faces=[6, 6])
            frames.append(_recv(ws, "view"))
        if env.state(pid)["world"]["dialogue"]["active"] is not None:   # digital: the server's own roll
            send("dialogue_choose", session=sid, step=2, option="privileged_reward")
            frames.append(_recv(ws, "view"))
        else:
            assert dice_mode == "digital"
        assert leaks(frames) == []
        assert checks_of(frames) == []
    finally:
        ws_cm.__exit__(None, None, None)
    # REST snapshot of the other hero and of the table display
    other = env.lan.get(f"{P}/{pid}/view", headers=h2).json()
    assert leaks(other) == []
    assert checks_of(other) == []
    # reconnect: a fresh socket of the other hero gets the same clean picture
    ws_cm = env.lan.websocket_connect(f"/ws/v2/playthroughs/{pid}")
    ws = ws_cm.__enter__()
    try:
        ws.send_json({"type": "auth", "token": t2})
        again = _recv(ws, "view")
        assert leaks(again) == [] and checks_of(again) == []
    finally:
        ws_cm.__exit__(None, None, None)
    # the table display (computer screen / projector)
    ws_cm = env.pc.websocket_connect(f"/ws/v2/playthroughs/{pid}")
    ws = ws_cm.__enter__()
    try:
        ws.send_json({"type": "auth", "as": "display"})
        table = _recv(ws, "view")
        assert leaks(table) == [] and checks_of(table) == []
    finally:
        ws_cm.__exit__(None, None, None)
    # the owner keeps the full story
    own = env.lan.get(f"{P}/{pid}/view", headers=h1).json()
    assert checks_of(own) and "q.motive" in json.dumps(own)
