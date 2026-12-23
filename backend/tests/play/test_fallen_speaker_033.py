"""0.3.3 A13: the hero who speaks falls in the middle of a conversation. The real server, ordinary requests of two phones
and of the computer: the survivor goes on without a touch on the fallen player's phone and without revoking it."""

from __future__ import annotations

import json
import uuid

import pytest

from app.store.campaigns import Campaigns

from .conftest import P
from .test_party_safety_033 import code, ok, view, wf

BIRCH = {"id": "dlg.birch", "kind": "dialogue", "name": "Birch", "universal": False, "start": "s", "nodes": [
    {"id": "s", "speaker": "Birch", "text": "The branch is low.", "options": [
        {"id": "under", "text": "Go under it", "ops": [{"op": "set_flag", "flag": "under"},
                                                       {"op": "damage", "amount": 50, "target": "self"}], "next": "fell"},
        {"id": "leave", "text": "Leave"}]},
    {"id": "fell", "speaker": "Birch", "text": "It strikes.", "options": [{"id": "bye", "text": "Leave"}]}]}


@pytest.fixture
def birch(env):
    cv = json.loads(wf.make_world([wf.scene("s1", placements=[{"id": "b", "ref": "npc.birch", "cell": {"x": 2, "y": 2}}])],
                                  extra_defs=[BIRCH, wf.npc("npc.birch", ["dlg.birch"])]).model_dump_json())
    cv["campaign_id"] = "camp.birch"
    with env.svc.store.sm() as db:
        Campaigns(env.svc.store).store_version(db, cv)
        db.commit()
    return env


def beside(st):
    st["characters"]["h1"]["pos"].update(x=1, y=2)
    st["characters"]["h2"]["pos"].update(x=1, y=4)
    st["turn"].update(side="heroes", active="h1", acted=False, movement_left=3)


def pair(env):
    pid = env.lobby("no_gm", cid="camp.birch", hero_count=2)
    devs = []
    for i in range(2):
        d = env.device(pid)
        env.seat(pid, d[0], f"h{i + 1}")
        devs.append(d)
    env.start(pid)
    env.write_state(pid, beside)
    return pid, devs


@pytest.mark.parametrize("private", [False, True])
@pytest.mark.parametrize("speaker", ["phone", "computer"])
def test_the_survivor_goes_on_without_the_phone_of_the_fallen(birch, private, speaker):
    env = birch
    pid, devs = pair(env)
    who, head = env.lan, devs[0][0]
    if speaker == "computer":                                  # the phone is lost before the talk: the computer plays h1
        assert env.pc.delete(f"{P}/{pid}/devices/{devs[0][1]}").status_code == 200
        who, head = env.pc, None
    ok(env.cmd(who, pid, "dialogue_start", headers=head, hero="h1", npc="s1.b", private=private))
    s = env.state(pid)["world"]["dialogue"]["active"]
    rev = view(env, pid)["revision"]
    last = {"session": s["id"], "step": s["step"], "option": "under"}
    twice = uuid.uuid4().hex
    first = ok(env.cmd(who, pid, "dialogue_choose", headers=head, rev=rev, command_id=twice, **last))
    again = env.cmd(who, pid, "dialogue_choose", headers=head, rev=rev, command_id=twice, **last).json()
    assert again["status"] in ("committed", "duplicate") and view(env, pid)["revision"] == first["revision"]
    st = env.state(pid)
    assert not st["characters"]["h1"]["alive"] and st["turn"]["active"] == "h2" and not st["outcome"]
    assert code(env.cmd(who, pid, "dialogue_choose", headers=head, **last)) in ("stale_choice", "not_open")
    others = json.dumps([view(env, pid, devs[1][0]), view(env, pid)], ensure_ascii=False)
    if private and speaker == "phone":
        assert "It strikes." not in others
    if speaker == "phone":
        assert "It strikes." in json.dumps(view(env, pid, head))         # after a reconnect too: it is in the journal
    ok(env.cmd(env.lan, pid, "end_turn", headers=devs[1][0], hero="h2"))
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    ok(env.cmd(env.lan, pid, "end_turn", headers=devs[1][0], hero="h2"))


def test_an_old_save_with_the_talk_of_a_fallen_hero_goes_on(birch):
    """Builds up to 4a7de41 kept the talk open: only the fallen player's phone could close it."""
    env = birch
    pid, devs = pair(env)
    ok(env.cmd(env.lan, pid, "dialogue_start", headers=devs[0][0], hero="h1", npc="s1.b", private=True))
    env.write_state(pid, lambda st: st["characters"]["h1"].update(alive=False, hp=0))
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    r = env.pc.post(f"{P}/{pid}/resume", json={})
    assert r.status_code == 200
    st = env.state(pid)
    assert st["world"]["dialogue"]["active"] is None and st["turn"]["active"] == "h2"
    twice = env.pc.post(f"{P}/{pid}/resume", json={})             # a double click still changes nothing
    assert twice.status_code == 200 and view(env, pid)["revision"] == r.json()["revision"]
    ok(env.cmd(env.lan, pid, "end_turn", headers=devs[1][0], hero="h2"))
