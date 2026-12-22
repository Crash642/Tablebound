"""0.3.3 S1 / S2: a party is never lost behind a screen that cannot be played.

S1: after «exit without saving» or a restart the book opened a game the server had closed (`exited`): «your turn» on
the screen, `playthrough_finished` for every move. Here is the server's side of the way back: one manual save, the
same heroes, controllers, version and round, whatever closed the game and however often «continue» is pressed.
S2: a phone that dropped out before answering a passage blocked the passage and the save for everybody. The one who
called, the host and the GM can take the proposal back; nobody can answer for the missing player.
"""

from __future__ import annotations

import json
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.api.play import service_for
from app.main import create_app
from app.services.lan import mark_lan
from app.store.campaigns import Campaigns

from .conftest import Env, LoopbackClient, P, publish

wf = pytest.importorskip("game.world_factory")
TRANS = [{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"}]
GIFT = {"id": "dlg.gift", "kind": "dialogue", "name": "Gift", "universal": False, "start": "a", "nodes": [
    {"id": "a", "speaker": "Keeper", "text": "Take it.", "options": [
        {"id": "take", "text": "Take", "ops": [{"op": "give_item", "item": "pot.heal"}], "next": "b"},
        {"id": "no", "text": "Leave"}]},
    {"id": "b", "speaker": "Keeper", "text": "Good.", "options": [{"id": "bye", "text": "Leave"}]}]}


def world(env, cid="camp.world", version=1, note=""):
    cv = json.loads(wf.make_world(
        [wf.scene("s1", placements=[{"id": "keeper", "ref": "npc.keeper", "cell": {"x": 2, "y": 2}}]), wf.scene("s2")],
        extra_defs=[GIFT, wf.npc("npc.keeper", ["dlg.gift"])], transitions=TRANS).model_dump_json())
    cv["campaign_id"], cv["version"] = cid, version
    cv["campaign"]["description"] = note
    with env.svc.store.sm() as db:
        Campaigns(env.svc.store).store_version(db, cv)
        db.commit()


def solo(env, cid="camp.world", heroes=1):
    pid = env.lobby("solo", cid=cid, hero_count=heroes)
    for i in range(heroes):
        env.seat(pid, {}, f"h{i + 1}", client=env.pc)
    env.start(pid)
    return pid


def pair(env, cid="camp.world", heroes=2):
    pid = env.lobby("no_gm", cid=cid, hero_count=heroes)
    phones = []
    for i in range(heroes):
        h, _, _ = env.device(pid)
        env.seat(pid, h, f"h{i + 1}")
        phones.append(h)
    env.start(pid)
    return pid, phones


def view(env, pid, headers=None):
    r = (env.lan if headers else env.pc).get(f"{P}/{pid}/view", headers=headers or {})
    assert r.status_code == 200, r.text
    return r.json()


def ok(r):
    assert r.status_code == 200 and r.json()["status"] == "committed", r.text
    return r.json()


def code(r):
    body = r.json()
    return (body.get("error") or {}).get("code") or (body.get("rejection") or {}).get("code")


def save(env, pid):
    r = env.pc.post(f"{P}/{pid}/save-and-finish", json={})
    assert r.status_code == 200, r.text
    return env.svc.plays.get_save(pid)


def resume(env, pid, **kw):
    return env.pc.post(f"{P}/{pid}/resume", json=kw)


# ------------------------------------------------------------------ S1

def test_the_party_goes_on_from_its_save_after_an_exit_without_saving(env):
    pid = solo(env, cid="camp.test")
    kept = save(env, pid)
    assert view(env, pid)["status"] == "finished" and view(env, pid)["has_save"] is True
    first = resume(env, pid).json()
    assert first["status"] == "active" and "has_save" not in first
    ok(env.cmd(env.pc, pid, "end_turn", hero="h1"))                       # the turn the player then throws away
    gone_on = env.state(pid)
    assert gone_on != kept["state"]
    assert env.pc.post(f"{P}/{pid}/exit").status_code == 200

    closed = view(env, pid)                                               # what the book opens again
    assert closed["status"] == "exited" and closed["has_save"] is True
    assert code(env.cmd(env.pc, pid, "end_turn", hero="h1")) == "playthrough_finished"
    back = resume(env, pid).json()
    assert back["status"] == "active" and env.state(pid) == kept["state"]  # the last manual point, not the dropped turn
    assert back["view"]["round"] == kept["state"]["turn"]["round"] and back["revision"] > first["revision"]
    ok(env.cmd(env.pc, pid, "end_turn", hero="h1"))                       # and the hero really moves on
    again = save(env, pid)
    assert again["state"] != kept["state"]                                # the next manual save replaces the point
    assert resume(env, pid).status_code == 200 and env.state(pid) == again["state"]


def test_pressing_continue_twice_does_not_start_or_roll_back_anything(env):
    pid = solo(env, cid="camp.test")
    save(env, pid)
    one = resume(env, pid).json()
    placing = (one["view"].get("table") or {}).get("place_seq")
    two = resume(env, pid)
    assert two.status_code == 200 and two.json()["revision"] == one["revision"]
    assert (two.json()["view"].get("table") or {}).get("place_seq") == placing    # the figures are not asked for again
    assert env.pc.get("/api/v2/saves").json()[0]["unsaved_progress"] is False     # nothing has been played yet
    ok(env.cmd(env.pc, pid, "end_turn", hero="h1"))
    now = env.state(pid)
    late = resume(env, pid)                                               # a second window, late
    assert late.status_code == 409 and code(late) == "unsaved_progress" and env.state(pid) == now
    assert env.pc.get("/api/v2/saves").json()[0]["unsaved_progress"] is True
    # two clicks that really arrive together
    save(env, pid)
    with ThreadPoolExecutor(2) as pool:
        both = [f.result() for f in [pool.submit(resume, env, pid) for _ in range(2)]]
    assert [r.status_code for r in both] == [200, 200]
    assert both[0].json()["revision"] == both[1].json()["revision"]


def test_two_phones_keep_their_heroes_and_the_order_of_turns(env):
    world(env)
    pid, (h1, h2) = pair(env)
    save(env, pid)
    assert resume(env, pid).status_code == 200
    ok(env.cmd(env.lan, pid, "end_turn", headers=h1, hero="h1"))
    kept = save(env, pid)
    assert kept["state"]["turn"]["active"] == "h2"
    resume(env, pid)
    ok(env.cmd(env.lan, pid, "end_turn", headers=h2, hero="h2"))
    env.pc.post(f"{P}/{pid}/exit")
    assert [view(env, pid, h)["status"] for h in (h1, h2)] == ["exited", "exited"]
    assert resume(env, pid).status_code == 200
    assert [view(env, pid, h)["view"]["viewer"] for h in (h1, h2)] == ["h1", "h2"]      # the same phones, no new code
    assert code(env.cmd(env.lan, pid, "end_turn", headers=h1, hero="h1")) == "not_your_turn"
    ok(env.cmd(env.lan, pid, "end_turn", headers=h2, hero="h2"))


def test_the_control_of_an_exited_game_can_be_chosen_like_that_of_a_finished_one(env):
    world(env)
    pid = solo(env, heroes=2)
    kept = save(env, pid)["state"]
    resume(env, pid)
    env.pc.post(f"{P}/{pid}/exit")
    assert env.pc.post(f"{P}/{pid}/control", json={"control": "phones"}).status_code == 200
    phones = []
    for seat in ("h1", "h2"):
        h, _, _ = env.device(pid)
        assert env.lan.post(f"{P}/{pid}/seats/{seat}/claim", headers=h).status_code == 200
        assert env.lan.post(f"{P}/{pid}/seats/{seat}/ready", headers=h, json={"ready": True}).status_code == 200
        phones.append(h)
    assert resume(env, pid).status_code == 200
    assert env.state(pid)["turn"] == kept["turn"]
    ok(env.cmd(env.lan, pid, "end_turn", headers=phones[0], hero="h1"))
    assert resume(env, pid).status_code == 409                                    # it runs: nothing is rolled back


def test_a_save_inside_a_conversation_gives_its_reward_once_and_stays_on_its_version(env):
    world(env, note="first edition")
    pid = solo(env)
    ok(env.cmd(env.pc, pid, "dialogue_start", hero="h1", npc="s1.keeper"))
    talk = env.state(pid)["world"]["dialogue"]["active"]
    save(env, pid)
    world(env, version=2, note="second edition")                                  # a newer edition is published meanwhile
    for _ in range(2):
        assert resume(env, pid).status_code == 200
        assert env.state(pid)["world"]["dialogue"]["active"] == talk
        assert env.svc.plays.version_of(pid)["campaign"]["description"] == "first edition"
        before = env.state(pid)["characters"]["h1"]["inventory"].count("pot.heal")
        ok(env.cmd(env.pc, pid, "dialogue_choose", session=talk["id"], step=talk["step"], option="take"))
        assert env.state(pid)["characters"]["h1"]["inventory"].count("pot.heal") == before + 1
        assert code(env.cmd(env.pc, pid, "dialogue_choose", session=talk["id"], step=talk["step"], option="take")) == "stale_choice"
        env.pc.post(f"{P}/{pid}/exit")                                            # the reward goes with the dropped answer


def test_a_restart_closes_the_unsaved_game_and_says_whether_it_can_go_on(tmp_path, installed):
    data = tmp_path / "data"
    shutil.copytree(installed, data)

    def opened():
        app = create_app(data)
        e = Env(app, LoopbackClient(app), TestClient(mark_lan(app)))
        e.svc = service_for(data)
        return e

    a = opened()
    publish(a.svc)
    with_save, without = solo(a, cid="camp.test"), solo(a, cid="camp.test")
    kept = save(a, with_save)
    resume(a, with_save)
    ok(a.cmd(a.pc, with_save, "end_turn", hero="h1"))
    a.app.state.store.close()                                                     # the process is gone: no exit, no save

    b = opened()
    assert [(view(b, p)["status"], view(b, p)["has_save"]) for p in (with_save, without)] == [("exited", True), ("exited", False)]
    assert resume(b, with_save).status_code == 200 and b.state(with_save) == kept["state"]
    ok(b.cmd(b.pc, with_save, "end_turn", hero="h1"))
    no = resume(b, without)
    assert no.status_code == 404 and code(no) == "no_save"
    b.app.state.store.close()


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
def test_an_ending_is_looked_at_and_never_played_on(env, outcome):
    pid = solo(env, cid="camp.test")
    env.write_state(pid, lambda st: st.update(outcome=outcome))
    save(env, pid)
    assert resume(env, pid).status_code == 200
    v = view(env, pid)["view"]
    assert v["outcome"] == outcome and not v.get("legal_moves")
    r = env.cmd(env.pc, pid, "end_turn", hero="h1")
    assert r.json()["status"] == "rejected" and env.state(pid)["outcome"] == outcome


# ------------------------------------------------------------------ S2

def at_the_exit(env, pid, heroes=2):
    def place(st):
        for i, (x, y) in enumerate([(9, 2), (8, 2), (8, 3)][:heroes]):
            st["characters"][f"h{i + 1}"]["pos"].update({"scene": "s1", "x": x, "y": y})
        st["turn"].update({"side": "heroes", "active": "h1", "acted": False})
    env.write_state(pid, place)


def propose(env, pid, h1):
    ok(env.cmd(env.lan, pid, "travel", headers=h1, hero="h1", transition="t1"))
    return env.state(pid)["pause"]["data"]["proposal"]


@pytest.mark.parametrize("who", ["initiator", "host"])
def test_a_proposal_nobody_answers_is_taken_back_and_the_game_can_be_saved(env, who):
    world(env)
    pid, (h1, h2) = pair(env)
    at_the_exit(env, pid)
    where = {h: env.state(pid)["characters"][h]["pos"] for h in ("h1", "h2")}
    tr = propose(env, pid, h1)
    refused = env.pc.post(f"{P}/{pid}/save-and-finish", json={})
    assert refused.status_code == 409 and code(refused) == "transition_in_progress"        # an open vote is protected
    if who == "initiator":
        ok(env.cmd(env.lan, pid, "ack", headers=h1, hero="h1", accept=False, proposal=tr))
    else:
        ok(env.cmd(env.pc, pid, "ack", accept=False, proposal=tr))
    st = env.state(pid)
    assert st["pause"] is None and st["scene"] == "s1"
    assert {h: st["characters"][h]["pos"] for h in ("h1", "h2")} == where
    # the player who was away comes back to the present, and an answer to the old question changes nothing
    assert view(env, pid, h2)["view"]["pause"] is None
    assert env.cmd(env.lan, pid, "ack", headers=h2, hero="h2", accept=True, proposal=tr).json()["status"] == "rejected"
    assert save(env, pid)["state"]["scene"] == "s1"
    assert resume(env, pid).status_code == 200
    new = propose(env, pid, h1)
    assert new != tr
    for late in (True, False):                                                             # neither yes nor no
        r = env.cmd(env.lan, pid, "ack", headers=h2, hero="h2", accept=late, proposal=tr)
        assert r.json()["status"] == "rejected" and code(r) == "stale_proposal"
    ok(env.cmd(env.lan, pid, "ack", headers=h2, hero="h2", accept=True, proposal=new))
    assert env.state(pid)["scene"] == "s2"


def test_nobody_answers_or_withdraws_for_the_missing_player(env):
    world(env)
    pid, (h1, h2, h3) = pair(env, heroes=3)
    at_the_exit(env, pid, 3)
    tr = propose(env, pid, h1)
    ok(env.cmd(env.lan, pid, "ack", headers=h2, hero="h2", accept=True, proposal=tr))
    spare, _, _ = env.device(pid, name="Запасной")
    for client, headers, hero in ((env.lan, spare, "h3"), (env.lan, h1, "h3"), (env.lan, h2, "h3")):
        r = env.cmd(client, pid, "ack", headers=headers, hero=hero, accept=True, proposal=tr)
        assert r.status_code == 403 or r.json()["status"] == "rejected", r.text
    assert env.cmd(env.pc, pid, "ack", accept=True, proposal=tr).json()["status"] == "rejected"     # nor the host
    assert env.cmd(env.lan, pid, "ack", headers=h2, hero="h2", accept=False, proposal=tr).json()["status"] == "rejected"
    st = env.state(pid)
    assert st["pause"]["awaiting"] == ["h3"] and st["scene"] == "s1"
    ok(env.cmd(env.lan, pid, "ack", headers=h3, hero="h3", accept=False, proposal=tr))              # their own refusal
    assert env.state(pid)["pause"] is None and env.state(pid)["scene"] == "s1"


def test_the_last_vote_and_the_withdrawal_have_one_outcome(env):
    world(env)
    pid, (h1, h2) = pair(env)
    seen = set()
    for _ in range(6):
        at_the_exit(env, pid)
        env.write_state(pid, lambda st: st.update(scene="s1"))
        tr = propose(env, pid, h1)
        rev = view(env, pid)["revision"]
        with ThreadPoolExecutor(2) as pool:
            a = pool.submit(env.cmd, env.lan, pid, "ack", rev, h2, uuid.uuid4().hex, hero="h2", accept=True, proposal=tr)
            b = pool.submit(env.cmd, env.pc, pid, "ack", rev, None, uuid.uuid4().hex, accept=False, proposal=tr)
            yes, no = a.result(), b.result()
        won = [r.status_code == 200 and r.json()["status"] == "committed" for r in (yes, no)]
        st = env.state(pid)
        assert sorted(won) == [False, True] and st["pause"] is None
        assert st["scene"] == ("s2" if won[0] else "s1")
        seen.add(st["scene"])
    assert seen <= {"s1", "s2"}
