"""Owner's decision of 23.12: the players agree among themselves who carries a story item to whom. The game neither hints
who holds it nor opens the answer to the others; the one who carries it can always act while the script allows it.

A small independent story on the real server with two phones (their roles swapped), one hero at the computer, and a
private first visit: the companion looks and leaves, then the carrier comes and makes the offering, once."""

from __future__ import annotations

import json
import uuid

import pytest

from app.store.campaigns import Campaigns

from .conftest import P
from .test_party_safety_033 import code, ok, view, wf

BREAD = {"id": "it.bread", "name": "Warm bread", "kind": "item"}
BAKER = {"id": "dlg.baker", "kind": "dialogue", "name": "Baker", "universal": False, "start": "s", "nodes": [
    {"id": "s", "speaker": "Baker", "text": "Fresh!", "options": [
        {"id": "take", "text": "Take a loaf", "condition": {"flag_absent": "sold"},
         "ops": [{"op": "set_flag", "flag": "sold"}, {"op": "give_item", "item": "it.bread"}]},
        {"id": "bye", "text": "Leave"}]}]}
STABLE = {"id": "dlg.stable", "kind": "dialogue", "name": "Stable", "universal": False, "start": "s", "nodes": [
    {"id": "s", "speaker": "Keeper", "text": "Listen.", "options": [
        {"id": "look", "text": "Look inside", "condition": {"flag_absent": "looked"},
         "ops": [{"op": "set_flag", "flag": "looked"}], "next": "seen"},
        {"id": "offer", "text": "Lay the loaf down", "condition": {"has_item": "it.bread", "flag": "looked", "flag_absent": "fed"},
         "ops": [{"op": "remove_item", "item": "it.bread"}, {"op": "set_flag", "flag": "fed"}], "next": "thanks"},
        {"id": "bye", "text": "To the map"}]},
    {"id": "seen", "speaker": "Keeper", "text": "Small footprints.", "options": [{"id": "map", "text": "To the map"}]},
    {"id": "thanks", "speaker": "Keeper", "text": "Two small hands take it.", "options": [{"id": "map", "text": "To the map"}]}]}


@pytest.fixture
def yard(env):
    cv = json.loads(wf.make_world(
        [wf.scene("s1", placements=[{"id": "baker", "ref": "npc.baker", "cell": {"x": 2, "y": 2}},
                                    {"id": "keeper", "ref": "npc.keeper", "cell": {"x": 5, "y": 2}}],
                  triggers=[{"id": "t", "source": "flag", "condition": {"flag": "fed"},
                             "ops": [{"op": "give_item", "item": "pot.heal"}]}]), wf.scene("s2")],
        extra_defs=[BREAD, BAKER, STABLE, wf.npc("npc.baker", ["dlg.baker"]), wf.npc("npc.keeper", ["dlg.stable"]),
                    wf.quest("q.feed", "flag", flag="fed", activation="initial")],
        quests=[{"quest": "q.feed"}],
        transitions=[{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"}]).model_dump_json())
    cv["campaign_id"] = "camp.yard"
    with env.svc.store.sm() as db:
        Campaigns(env.svc.store).store_version(db, cv)
        db.commit()
    return env


class Table:
    """The heroes of one game, each with the client that plays it."""

    def __init__(self, env, heroes):
        self.env, self.n = env, heroes
        self.pid = env.lobby("solo" if heroes == 1 else "no_gm", cid="camp.yard", hero_count=heroes)
        self.heads = []
        for i in range(heroes):
            head = {} if heroes == 1 else env.device(self.pid)[0]
            env.seat(self.pid, head, f"h{i + 1}", **({"client": env.pc} if heroes == 1 else {}))
            self.heads.append(head)
        env.start(self.pid)

    def at(self, hero, x):
        """Its turn, beside the one who stands at x (a prepared place, not a way of playing)."""
        def put(st):
            for i, h in enumerate(st["heroes"]):
                st["characters"][h]["pos"].update(x=x if h == hero else 1, y=1 if h == hero else 4 + i % 2)
            st["turn"].update(side="heroes", active=hero, acted=False, movement_left=3)
        self.env.write_state(self.pid, put)

    def send(self, who, type_, **kw):
        head = self.heads[int(who[1]) - 1]
        return self.env.cmd(self.env.lan if head else self.env.pc, self.pid, type_, headers=head or None, **kw)

    def talk(self, hero, npc, private=False):
        ok(self.send(hero, "dialogue_start", hero=hero, npc=f"s1.{npc}", private=private))
        return self.env.state(self.pid)["world"]["dialogue"]["active"]

    def answer(self, hero, option, **kw):
        s = self.env.state(self.pid)["world"]["dialogue"]["active"]
        return self.send(hero, "dialogue_choose", session=s["id"], step=s["step"], option=option, **kw)

    def bag(self, hero):
        return self.env.state(self.pid)["characters"][hero]["inventory"]

    def seen(self, hero=None):
        head = self.heads[int(hero[1]) - 1] if hero else None
        return view(self.env, self.pid, head or None)["view"]


@pytest.mark.parametrize("carrier,first,private", [("h1", "h2", False), ("h2", "h1", False), ("h1", "h2", True), ("h1", "h1", False)])
def test_the_carrier_makes_the_offering_after_a_companion_only_looked(yard, carrier, first, private):
    t = Table(yard, 1 if carrier == first else 2)
    t.at(carrier, 2)
    t.talk(carrier, "baker")
    ok(t.answer(carrier, "take"))
    if yard.state(t.pid)["world"]["dialogue"]["active"]:
        ok(t.answer(carrier, "bye"))
    assert t.bag(carrier).count("it.bread") == 1

    t.at(first, 5)
    s = t.talk(first, "keeper", private)
    if carrier != first:
        # the companion learns neither who carries the loaf nor that somebody does, and cannot spend it
        mine = t.seen(first)
        texts = json.dumps([mine["world"], mine["quests"], mine["chronicle"][-3:], t.seen()["world"]])
        assert "holder" not in texts and "it.bread" not in json.dumps(mine["me"])
        assert not next((o for o in mine["world"]["dialogue"]["options"] if o["id"] == "offer"), {}).get("available")
        assert code(t.answer(first, "offer")) == "option_unavailable"
    ok(t.answer(first, "look"))
    ok(t.answer(first, "map"))                                    # back to the map: nothing was decided
    assert t.bag(carrier).count("it.bread") == 1

    t.at(carrier, 5)
    s = t.talk(carrier, "keeper")
    call = dict(session=s["id"], step=s["step"], option="offer")
    rev, one = view(yard, t.pid)["revision"], uuid.uuid4().hex
    ok(t.send(carrier, "dialogue_choose", rev=rev, command_id=one, **call))
    t.send(carrier, "dialogue_choose", rev=rev, command_id=one, **call)          # the same tap sent again after a lost answer
    assert t.send(carrier, "dialogue_choose", **call).json()["status"] == "rejected"      # a second tap
    st = yard.state(t.pid)
    potions = sum(c["inventory"].count("pot.heal") for c in st["characters"].values() if c["side"] == "hero")
    assert not t.bag(carrier).count("it.bread") and st["flags"]["fed"] and st["quests"]["q.feed"]["status"] == "done"
    if yard.state(t.pid)["world"]["dialogue"]["active"]:
        ok(t.answer(carrier, "map"))

    assert yard.pc.post(f"{P}/{t.pid}/save-and-finish", json={}).status_code == 200     # and after a return to the game
    assert yard.pc.post(f"{P}/{t.pid}/resume", json={}).status_code == 200
    t.at(carrier, 5)
    t.talk(carrier, "keeper")
    assert code(t.answer(carrier, "offer")) == "option_unavailable"
    ok(t.answer(carrier, "bye"))
    now = yard.state(t.pid)
    assert potions == sum(c["inventory"].count("pot.heal") for c in now["characters"].values() if c["side"] == "hero")
    assert sum(e["kind"] == "quest_done" for e in now["chronicle"]) == 1


def test_the_right_to_act_does_not_arise_after_the_place_was_left(yard):
    t = Table(yard, 2)
    t.at("h1", 2)
    t.talk("h1", "baker")
    ok(t.answer("h1", "take"))
    if yard.state(t.pid)["world"]["dialogue"]["active"]:
        ok(t.answer("h1", "bye"))
    t.at("h2", 5)
    old = t.talk("h2", "keeper")
    ok(t.answer("h2", "look"))
    ok(t.answer("h2", "map"))

    def gathered(st):
        for i, h in enumerate(st["heroes"]):
            st["characters"][h]["pos"].update(x=9 - i, y=2)
        st["turn"].update(side="heroes", active="h1", acted=False, movement_left=3)
    yard.write_state(t.pid, gathered)
    r = t.send("h1", "travel", hero="h1", transition="t1").json()
    assert r["status"] == "committed", r["error"]
    p = yard.state(t.pid)["pause"]
    for h in list(p["awaiting"]) if p else []:
        ok(t.send(h, "ack", hero=h, pause=p["id"], proposal=p["data"]["proposal"], accept=True))
    assert yard.state(t.pid)["scene"] == "s2"
    assert code(t.send("h1", "dialogue_choose", session=old["id"], step=old["step"], option="offer")) == "stale_choice"
    who = yard.state(t.pid)["turn"]["active"]
    assert code(t.send(who, "dialogue_start", hero=who, npc="s1.keeper")) == "unknown_target"
    assert t.bag("h1").count("it.bread") == 1 and not yard.state(t.pid)["flags"].get("fed")
