"""0.3.3 S4 / U9 / U10: what a returning player can be told — the decision taken, the reward and what it was for — and
what an attack or an ability says about its target before the tap."""

import json

from app.game.engine import ability_options, apply, hero_actions
from app.game.state import Playthrough
from app.game.views import hero_view, public_view

from .test_platform_033 import ANN, chest_game, flag, opt, pick, talk
from .test_stab_privacy import game as private_game
from .world_factory import hero, make_world, map_def, must, npc, quest, scene, start


def told(view, kind):
    return [c["data"] for c in view["chronicle"] if c["kind"] == kind]


def test_a_decision_is_told_apart_from_closing_the_talk():
    pt, ctx = chest_game()
    pt = talk(pt, ctx)
    pt, _ = pick(pt, ctx, "look")
    pt, _ = pick(pt, ctx, "map")
    look, leave = told(hero_view(pt, ctx, "ann"), "dialogue_choice")
    assert (look["text"], look["npc_name"], "exit" in look) == ("look", "npc.chest", False)
    assert leave["exit"] is True                                   # «to the map» closed the window: nothing was decided


def test_a_reward_names_the_thing_and_the_quest_it_was_given_for():
    say = {"id": "dlg.giver", "kind": "dialogue", "name": "Giver", "universal": False, "start": "s", "nodes": [
        {"id": "s", "speaker": "Giver", "text": "Well?", "options": [
            opt("gift", ops=[{"op": "give_item", "item": "pot.heal"}, flag("paid")]), opt("word", ops=[flag("told")]), opt("bye")]}]}
    v = make_world([scene(placements=[{"id": "g", "ref": "npc.giver", "cell": {"x": 2, "y": 2}}])], extra_defs=[
        say, npc("npc.giver", ["dlg.giver"]),
        quest("q.paid", "flag", flag="paid", activation="initial",
              rewards=[{"op": "give_item", "item": "key.iron"}, {"op": "give_item", "item": "pot.heal", "count": 2}]),
        quest("q.told", "flag", flag="told", activation="initial", rewards=[flag("known")])],
        quests=[{"quest": "q.paid"}, {"quest": "q.told"}])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")])
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.g"}, ANN)
    pt, _ = pick(pt, ctx, "gift")
    pt, _ = pick(pt, ctx, "word")
    pt = Playthrough.model_validate(json.loads(pt.model_dump_json()))          # the saved state tells the same
    mine = told(hero_view(pt, ctx, "ann"), "item_gained")
    names = {d.id: d.name for d in ctx.catalog.defs.values()}
    assert [(g["item_name"], g.get("quest_name")) for g in mine] == [
        (names["pot.heal"], None), (names["key.iron"], "q.paid"), (names["pot.heal"], "q.paid"), (names["pot.heal"], "q.paid")]
    given = {r["quest_name"]: (r["hero"], r["given"]) for r in told(hero_view(pt, ctx, "ann"), "quest_rewarded")}
    assert given == {"q.paid": ("ann", 3), "q.told": ("ann", 0)}              # a flag is not a thing to announce
    # the companion and the table learn that ann was rewarded, the things themselves stay in ann's bag
    for other in (hero_view(pt, ctx, "bob"), public_view(pt, ctx, [])):
        assert not told(other, "item_gained") and "key.iron" not in json.dumps(other["chronicle"])


def test_a_private_decision_is_recalled_to_its_owner_only_even_after_the_break():
    pt, ctx = private_game()
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.g"}, ANN)
    pt, _ = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "bribe"}, ANN)
    pt = Playthrough.model_validate(json.loads(pt.model_dump_json()))
    ann, bob, table = hero_view(pt, ctx, "ann"), hero_view(pt, ctx, "bob"), public_view(pt, ctx, [])
    assert [c["text"] for c in told(ann, "dialogue_choice")] == ["Slip him the purse"]
    assert ann["world"]["dialogue"]["text"] == "The guard pockets the coins silently"        # the talk is still open
    assert told(ann, "item_gained")[-1]["quest_name"] == "q.privatemotive"
    for other in (bob, table):
        assert not told(other, "dialogue_choice") and not other["world"]["dialogue"]
        assert "q.privatemotive" not in json.dumps(other) and "purse" not in json.dumps(other)


def test_a_thing_taken_from_a_chest_is_told_once():
    v = make_world([scene(placements=[{"id": "k", "ref": "key.iron", "cell": {"x": 2, "y": 2}}])])
    pt, ctx, _ = start(v, [hero("ann")], mode="solo")
    key = next(o["id"] for o in hero_view(pt, ctx, "ann")["objects"])
    pt, _ = must(pt, ctx, {"type": "take_item", "hero": "ann", "object": key}, ANN)
    v = hero_view(pt, ctx, "ann")
    assert pt.characters["ann"].inventory.count("key.iron") == 1
    assert told(v, "item_taken")[-1]["item_names"] and not told(v, "item_gained")


BOLT = {"id": "ab.bolt", "kind": "ability", "name": "Bolt", "target": "enemy", "range": 3, "context": "combat",
        "attack": {"name": "bolt", "stat": "intellect", "range": 3, "damage": 2, "accuracy": 1}}


def fight(cells, at=(1, 2)):
    wide = ["#" * 12] + ["#" + "." * 10 + "#"] * 5 + ["#" * 12]
    v = make_world([scene(map_id="map.wide", placements=[
        {"id": f"e{i}", "ref": "en.brute", "cell": {"x": x, "y": y}} for i, (x, y) in enumerate(cells)])],
        maps=[map_def("map.wide", wide, points=[{"id": "in", "kind": "entry", "cell": {"x": at[0], "y": at[1]}},
                                                {"id": "out", "kind": "exit", "cell": {"x": 11, "y": 2}}])], extra_defs=[BOLT])
    pt, ctx, _ = start(v, [hero("ann")], mode="solo")
    pt.characters["ann"].abilities.append("ab.bolt")
    pt.combat, pt.turn.side, pt.turn.active, pt.turn.acted = True, "heroes", "ann", False
    return pt, ctx


def test_an_ability_is_judged_against_each_enemy_like_the_plain_attack():
    pt, ctx = fight([(4, 2), (5, 2)])
    assert pt.characters["ann"].pos.cell() == (1, 2)
    pt.turn.movement_left = 1
    acts = hero_actions(pt, ctx, "ann")
    bolt = acts["abilities"]["ab.bolt"]
    e = {i: f"s1.e{i}" for i in range(2)}
    assert bolt[e[0]] == {"available": True, "reason": None}                    # exactly at its range
    assert bolt[e[1]]["reason"] == "out_of_range" and bolt[e[1]]["approach"]    # one cell too far: a step solves it
    # the verdict is the command's own
    for i, ok in ((0, True), (1, False)):
        out = apply(pt, {"type": "use_ability", "hero": "ann", "ability": "ab.bolt", "target": e[i]}, ctx.as_actor(ANN))
        assert out.ok is ok and (ok or out.rejection.code == "out_of_range")
    # no steps left: nothing is promised that the hero cannot walk to
    pt.turn.movement_left = 0
    assert "approach" not in hero_actions(pt, ctx, "ann")["abilities"]["ab.bolt"][e[1]]
    # cooldown and a spent turn come first
    pt.characters["ann"].cooldowns["ab.bolt"] = 2
    assert hero_actions(pt, ctx, "ann")["abilities"]["ab.bolt"][e[0]]["reason"] == "cooldown"


def test_the_correction_of_an_attack_is_told_apart_from_the_stat():
    pt, ctx = fight([(2, 2)])
    assert next(o for o in ability_options(pt, ctx, "ann") if o["id"] == "ab.bolt")["accuracy"] == 1
    hit = next(a for a in hero_actions(pt, ctx, "ann")["characters"]["s1.e0"] if a["type"] in ("attack", "unarmed"))
    assert hit["accuracy"] == 0
    assert all("accuracy" not in o for o in ability_options(pt, ctx, "ann") if o["id"] == "ab.rally")


def test_nobody_else_receives_the_verdicts():
    pt, ctx = fight([(2, 2)])
    assert "ab.bolt" in json.dumps(hero_view(pt, ctx, "ann")) and "ab.bolt" not in json.dumps(public_view(pt, ctx, []))
