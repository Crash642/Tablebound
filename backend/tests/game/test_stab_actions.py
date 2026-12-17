"""Stabilization D16/D17 (+D24/D25/D27/D29/D30 contract): the hero's action set comes from the server
(engine.hero_actions), judged by the same checks as the commands — one take per concrete item of a named object, no
take from a closed container, nothing offered while a conversation holds the game, targets out of reach carry the
reason, and the hero view carries the set for every hero the device controls."""

from app.game.engine import Actor, hero_actions
from app.game.views import gm_view, hero_view

from .test_stab_objects import DLG
from .world_factory import hero, make_world, must, npc, scene, start

P = Actor.player

CHEST = {"id": "obj.box", "kind": "world_object", "name": "Box", "subtype": "container", "states": ["closed", "open"],
         "initial_state": "closed", "interactions": [{"action": "open", "from_states": ["closed"], "to_state": "open"}]}


def _world():
    v = make_world([scene(placements=[
        {"id": "key", "ref": "key.iron", "cell": {"x": 2, "y": 2}},
        {"id": "box", "ref": "obj.box", "cell": {"x": 2, "y": 2}, "contents": ["key.iron", "pot.heal", "pot.heal"]},
        {"id": "om", "ref": "npc.old", "cell": {"x": 1, "y": 1}}])],
        extra_defs=[CHEST, DLG, npc("npc.old", ["dlg.give"])])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="solo")
    return pt, ctx


def test_d16_one_take_per_item_and_the_object_is_named_closed_container_offers_none():
    pt, ctx = _world()
    a = hero_actions(pt, ctx, "ann")
    assert a["objects"]["key"]["take"] == [{"item": "key.iron", "count": 1, "available": a["objects"]["key"]
                                               ["take"][0]["available"], "reason": a["objects"]["key"]["take"][0]["reason"]}]
    assert a["objects"]["box"]["take"] == []                        # D07: closed, nothing reachable
    pt.characters["ann"].pos = pt.characters["ann"].pos.model_copy(update={"x": 2, "y": 3})
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "box", "action": "open"}, P("ann"))
    a = hero_actions(pt, ctx, "ann")
    take = a["objects"]["box"]["take"]
    assert [(t["item"], t["count"]) for t in take] == [("key.iron", 1), ("pot.heal", 2)]
    assert all(t["available"] for t in take) and a["objects"]["key"]["take"][0]["available"]
    # taking one concrete item removes exactly that one; the loose key is a separate, named entry
    pt, _ = must(pt, ctx, {"type": "take_item", "hero": "ann", "object": "box", "item": "key.iron"}, P("ann"))
    a = hero_actions(pt, ctx, "ann")
    assert [t["item"] for t in a["objects"]["box"]["take"]] == ["pot.heal"]
    assert pt.characters["ann"].inventory.count("key.iron") == 1


def test_d17_an_open_dialogue_offers_nothing_on_the_map():
    pt, ctx = _world()
    pt.characters["ann"].pos = pt.characters["ann"].pos.model_copy(update={"x": 1, "y": 2})
    a = hero_actions(pt, ctx, "ann")
    assert a["blocked"] is None and a["characters"]["s1.om"] == [{"type": "talk", "available": True, "reason": None}]
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.om"}, P("ann"))
    a = hero_actions(pt, ctx, "ann")
    assert a["blocked"] == "dialogue_active"
    every = [x for o in a["objects"].values() for x in o["interactions"] + o["take"]] + \
            [x for c in a["characters"].values() for x in c]
    assert every and not any(x["available"] for x in every)
    assert {x["reason"] for x in every} <= {"dialogue_active", "not_available"}


def test_reasons_for_targets_out_of_reach_and_other_heroes_turn():
    pt, ctx = _world()
    pt.characters["ann"].pos = pt.characters["ann"].pos.model_copy(update={"x": 4, "y": 2})
    a = hero_actions(pt, ctx, "ann")
    assert a["characters"]["s1.om"][0]["reason"] == "too_far"
    assert a["objects"]["key"]["take"][0]["reason"] == "too_far"
    b = hero_actions(pt, ctx, "bob")
    assert b["blocked"] == "not_your_turn"


def test_views_carry_the_action_set_for_controlled_heroes_only():
    pt, ctx = _world()
    v = hero_view(pt, ctx, "ann", [], controlled=["ann"])
    assert set(v["actions_by_hero"]) == {"ann"} and set(v["abilities_by_hero"]) == {"ann"}
    v = hero_view(pt, ctx, "ann", [])                                   # solo: the device controls both
    assert set(v["actions_by_hero"]) == {"ann", "bob"}
    g = gm_view(pt, ctx, [])
    assert set(g["actions_by_hero"]) == {"ann", "bob"}


def test_d27_items_say_what_they_do_with_concrete_changes():
    from app.game.engine import item_options

    from .factory import start_game
    pt, ctx = start_game()
    ann = pt.characters["ann"]
    ann.inventory += ["gear.shield", "pot.heal", "key.iron", "tool.picks"]
    o = item_options(pt, ctx, "ann")
    by = {c["item"]: c for c in o["carried"]}
    shield = by["gear.shield"]["actions"]
    assert shield == [{"type": "equip", "slot": "shield", "replaces": None, "changes": {"defense": 1},
                       "available": True, "reason": None}]
    assert [a["type"] for a in by["pot.heal"]["actions"]] == ["use"]
    assert by["key.iron"]["actions"] == [] and by["tool.picks"]["actions"] == []   # no fake "use" button
    sword = next(e for e in o["equipped"] if e["slot"] == "weapon")
    assert sword["item"] == "wpn.sword" and sword["changes"].get("damage", 0) < 0
    # the simulation never touched the real character
    assert ann.equipped.get("shield") is None and "gear.shield" in ann.inventory
    # another hero's turn: the same list, closed with the reason
    pt.turn.active = "zzz"
    assert item_options(pt, ctx, "ann")["carried"][0]["actions"][0]["reason"] == "not_your_turn"
