"""Stabilization D01/D02: a secret dialogue answer and a secret motive's rewards never reach another hero or the
table (logs of every channel, views, pending check), while the owner keeps the full information."""

import json

from app.game.dice import ScriptedRng
from app.game.engine import Actor
from app.game.views import hero_view, public_view
from app.store.playthroughs import Audience, visible_log

from .world_factory import hero, make_world, must, npc, quest, scene, start

ANN, BOB = Actor.player("ann"), Actor.player("bob")


def opt(id_, text=None, **kw):
    return {"id": id_, "text": text or id_, **kw}


BRIBE_TEXT = "Slip him the purse"
NEXT_TEXT = "The guard pockets the coins silently"
CHAT = {"id": "dlg.gate", "kind": "dialogue", "name": "Gate", "universal": True, "start": "n1", "nodes": [
    {"id": "n1", "speaker": "Guard", "text": "Halt.", "options": [
        opt("bye"),
        opt("bribe", BRIBE_TEXT, condition={"quest_active": "q.privatemotive"},
            ops=[{"op": "set_flag", "flag": "bribed"}, {"op": "heal", "amount": 1, "target": "self"}], next="n2"),
        opt("sly", "Whisper the password", condition={"quest_active": "q.privatemotive"},
            check={"stat": "intellect", "difficulty": "normal"}, ops=[{"op": "give_item", "item": "pot.heal"}]),
    ]},
    {"id": "n2", "speaker": "Guard", "text": NEXT_TEXT, "options": [opt("leave")]},
]}
MOTIVE = quest("q.privatemotive", "flag", flag="bribed", secret=True, activation="initial",
               rewards=[{"op": "heal", "amount": 2, "target": "self"}, {"op": "damage", "amount": 1, "target": "self"},
                        {"op": "give_item", "item": "pot.heal"}])
DEFS = [CHAT, MOTIVE, npc("npc.guard", ["dlg.gate"])]
SECRETS = ("bribe", BRIBE_TEXT, NEXT_TEXT, "q.privatemotive", "privatemotive", "sly", "pot.heal")


def game(rng=None, dice_mode="digital"):
    v = make_world([scene(placements=[{"id": "g", "ref": "npc.guard", "cell": {"x": 2, "y": 2}}])], extra_defs=DEFS,
                   quests=[{"quest": "q.privatemotive", "assigned_to": "hero_slot", "hero_slot": 0}])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], rng=rng, dice_mode=dice_mode)
    pt.characters["ann"].hp -= 3          # room for the heal to show
    return pt, ctx


def leaks(blob) -> list[str]:
    text = json.dumps(blob, ensure_ascii=False)
    return [s for s in SECRETS if s in text]


def test_secret_answer_and_secret_reward_do_not_leak_but_reach_the_owner():
    pt, ctx = game()
    all_logs = []
    pt, out = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.g"}, ANN)
    all_logs += out.logs
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "bribe"}, ANN)
    all_logs += out.logs
    assert pt.quests["q.privatemotive"]["status"] == "done"
    raw = [e.model_dump(mode="json") for e in all_logs]
    bob_log = visible_log(raw, Audience("heroes", ("bob",)))
    table_log = visible_log(raw, Audience("public"))
    ann_log = visible_log(raw, Audience("heroes", ("ann",)))
    assert leaks(bob_log) == [] and leaks(table_log) == []
    # the visible consequence still reaches the table, neutrally (no cause/source)
    heals = [e for e in table_log if e["kind"] == "heal"]
    assert heals and all("cause" not in e["data"] and "source" not in e["data"] for e in heals)
    # the owner has the whole story
    ann_text = json.dumps(ann_log, ensure_ascii=False)
    assert "bribe" in ann_text and "q.privatemotive" in ann_text and "pot.heal" in ann_text
    assert not any(e["audience"].startswith("others:") for e in ann_log)       # no duplicated neutral copy
    # views (REST snapshot, WS frame and reconnect all build these)
    assert leaks(hero_view(pt, ctx, "bob", all_logs)) == []
    assert leaks(public_view(pt, ctx, all_logs)) == []
    ann_view = hero_view(pt, ctx, "ann", all_logs)
    assert ann_view["world"]["dialogue"]["text"] == NEXT_TEXT
    assert any(q["id"] == "q.privatemotive" for q in ann_view["quests"])
    bob_view = hero_view(pt, ctx, "bob", all_logs)
    assert bob_view["world"]["dialogue"] is None and bob_view["world"]["dialogue_busy"]["hero"] == "ann"


def test_secret_risky_answer_check_is_private_in_physical_mode():
    pt, ctx = game(dice_mode="physical")
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.g"}, ANN)
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "sly"}, ANN)
    raw = [e.model_dump(mode="json") for e in out.logs]
    assert leaks(visible_log(raw, Audience("heroes", ("bob",)))) == []
    assert [e for e in visible_log(raw, Audience("heroes", ("bob",))) if e["kind"].startswith("check")] == []
    bob_pending = hero_view(pt, ctx, "bob")["pending"]
    assert bob_pending == {"check": pt.pending.id, "hero": "ann", "private": True}
    assert hero_view(pt, ctx, "ann")["my_pending"]["stat"] == "intellect"
    pt, out = must(pt, ctx, {"type": "roll", "hero": "ann", "check_id": pt.pending.id, "faces": [6, 6]}, ANN)
    raw = [e.model_dump(mode="json") for e in out.logs]
    assert leaks(visible_log(raw, Audience("heroes", ("bob",)))) == []
    assert "pot.heal" in json.dumps(visible_log(raw, Audience("heroes", ("ann",))))


def test_public_answers_stay_public():
    pt, ctx = game(rng=ScriptedRng())
    pt, out = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.g"}, ANN)
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "bye"}, ANN)
    raw = [e.model_dump(mode="json") for e in out.logs]
    assert any(e["kind"] == "dialogue_choice" for e in visible_log(raw, Audience("heroes", ("bob",))))
