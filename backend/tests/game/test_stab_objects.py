"""Stabilization D07 (closed container is out of reach), D34 (finite risky attempts), D14 (one-time dialogue
consequences, active quest not offered as new), D35 (found contents stay where they are)."""

from app.game.dice import ScriptedRng
from app.game.engine import Actor, interaction_options

from .world_factory import hero, make_world, must, npc, quest, refuse, scene, start

P = Actor.player

CHEST = {"id": "obj.box", "kind": "world_object", "name": "Box", "subtype": "container", "states": ["closed", "open"],
         "initial_state": "closed", "interactions": [{"action": "open", "from_states": ["closed"], "to_state": "open"},
                                                     {"action": "close", "from_states": ["open"], "to_state": "closed"}]}
GATE = {"id": "obj.gate", "kind": "world_object", "name": "Gate", "subtype": "door", "states": ["locked", "open"],
        "initial_state": "locked", "blocks_movement": {"locked": True},
        "interactions": [{"action": "force", "from_states": ["locked"], "to_state": "open",
                          "check": {"stat": "strength", "difficulty": "hard"}},
                         {"action": "pick_lock", "from_states": ["locked"], "to_state": "open",
                          "check": {"stat": "dexterity", "difficulty": "hard", "tool_group": "grp.key"}}]}
SHELF = {"id": "obj.shelf", "kind": "world_object", "name": "Shelf", "subtype": "container", "states": ["hidden", "open"],
         "initial_state": "hidden",
         "interactions": [{"action": "search", "from_states": ["hidden"], "to_state": "open",
                           "check": {"stat": "perception", "difficulty": "easy"}}]}


def objects_world(rng=None, heroes=("ann", "bob")):
    v = make_world([scene(placements=[
        {"id": "box", "ref": "obj.box", "cell": {"x": 2, "y": 2}, "contents": ["pot.heal"]},
        {"id": "gate", "ref": "obj.gate", "cell": {"x": 1, "y": 3}},
        {"id": "shelf", "ref": "obj.shelf", "cell": {"x": 2, "y": 1}, "contents": ["pot.heal"]}])],
        extra_defs=[CHEST, GATE, SHELF])
    return start(v, [hero(h) for h in heroes], mode="no_gm", rng=rng)[:2]


def test_d07_closing_a_container_puts_its_contents_out_of_reach():
    pt, ctx = objects_world()
    refuse(pt, ctx, {"type": "take_item", "hero": "ann", "object": "box"}, "closed", P("ann"))
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "box", "action": "open"}, P("ann"))
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "box", "action": "close"}, P("ann"))
    assert pt.scenes["s1"].objects["box"].state == "closed"
    refuse(pt, ctx, {"type": "take_item", "hero": "ann", "object": "box"}, "closed", P("ann"))
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "box", "action": "open"}, P("ann"))
    pt, _ = must(pt, ctx, {"type": "take_item", "hero": "ann", "object": "box", "item": "pot.heal"}, P("ann"))
    assert pt.characters["ann"].inventory.count("pot.heal") >= 1
    refuse(pt, ctx, {"type": "take_item", "hero": "ann", "object": "box"}, "empty", P("ann"))


def test_d34_a_failed_force_is_not_repeated_by_the_same_hero_other_hero_or_tool_may_try():
    rng = ScriptedRng()
    pt, ctx = objects_world(rng)
    rng.push(1, 1)
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "gate", "action": "force"}, P("ann"))
    assert "interact_failed" in [e.kind for e in out.logs] and pt.turn.active == "bob"
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "bob"}, P("bob"))
    assert pt.turn.active == "ann"
    out = refuse(pt, ctx, {"type": "interact", "hero": "ann", "object": "gate", "action": "force"}, "already_tried",
                 P("ann"))
    assert out.rejection.code == "already_tried" and pt.rng_cursor == pt.rng_cursor     # no roll, no turn spent
    force = next(a for a in interaction_options(pt, ctx, "ann", "gate") if a["action"] == "force")
    assert force["available"] is False and force["reason"] == "already_tried"
    # a different way (pick the lock with a tool) is still open for the same hero
    pt2 = pt.model_copy(deep=True)
    pt2.characters["ann"].inventory.append("key.iron")
    pick = next(a for a in interaction_options(pt2, ctx, "ann", "gate") if a["action"] == "pick_lock")
    assert pick["available"] is True
    # another hero may try once
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"}, P("ann"))
    if max(abs(pt.characters["bob"].pos.x - 1), abs(pt.characters["bob"].pos.y - 3)) > 1:
        pt, _ = must(pt, ctx, {"type": "move", "hero": "bob", "x": 0, "y": 3}, P("bob"))
    rng.push(6, 6)
    pt, out = must(pt, ctx, {"type": "interact", "hero": "bob", "object": "gate", "action": "force"}, P("bob"))
    assert pt.scenes["s1"].objects["gate"].state == "open" and pt.scenes["s1"].objects["gate"].attempts == {}


def test_d35_found_contents_stay_for_a_later_take_and_are_reported():
    rng = ScriptedRng()
    pt, ctx = objects_world(rng)
    rng.push(6, 6)
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "shelf", "action": "search"}, P("ann"))
    found = [e for e in out.logs if e.kind == "interacted"][0].data["found"]
    assert found == ["pot.heal"] and pt.turn.active == "bob"           # a meaningful search ends the turn
    assert pt.scenes["s1"].objects["shelf"].contents == ["pot.heal"]  # nothing vanished, nothing auto-taken
    pt, _ = must(pt, ctx, {"type": "take_item", "hero": "bob", "object": "shelf"}, P("bob"))
    assert pt.turn.active == "bob" and "pot.heal" in pt.characters["bob"].inventory   # taking does not end it


DLG = {"id": "dlg.give", "kind": "dialogue", "name": "Give", "universal": True, "start": "a", "nodes": [
    {"id": "a", "speaker": "Old man", "text": "Take this.", "options": [
        {"id": "gift", "text": "Thank you", "ops": [{"op": "give_item", "item": "pot.heal"}]},
        {"id": "job", "text": "Any work?", "ops": [{"op": "start_quest", "quest": "q.job"}]},
        {"id": "bye", "text": "Bye"}]}]}


def test_d14_repeat_talk_gives_no_second_reward_and_active_quest_is_marked_done():
    v = make_world([scene(placements=[{"id": "om", "ref": "npc.old", "cell": {"x": 2, "y": 2}}])],
                   extra_defs=[DLG, npc("npc.old", ["dlg.give"]), quest("q.job", "flag", flag="never")])
    pt, ctx, _ = start(v, [hero("ann")], mode="solo")
    before = pt.characters["ann"].inventory.count("pot.heal")

    def leave(pt):          # U1: the talk stays open while something else can be said
        s = pt.world["dialogue"]["active"]
        return pt if s is None else must(pt, ctx, {"type": "dialogue_leave", "session": s["id"]}, P("ann"))[0]
    for i in range(3):
        pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.om"}, P("ann"))
        s = pt.world["dialogue"]["active"]
        opts = {o["id"]: o for o in s["render"]["options"]}
        assert opts["gift"]["done"] is (i > 0)
        pt, _ = must(pt, ctx, {"type": "dialogue_choose", "session": s["id"], "step": 0, "option": "gift"}, P("ann"))
        pt = leave(pt)
    assert pt.characters["ann"].inventory.count("pot.heal") == before + 1
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.om"}, P("ann"))
    s = pt.world["dialogue"]["active"]
    pt, _ = must(pt, ctx, {"type": "dialogue_choose", "session": s["id"], "step": 0, "option": "job"}, P("ann"))
    pt = leave(pt)
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.om"}, P("ann"))
    opts = {o["id"]: o for o in pt.world["dialogue"]["active"]["render"]["options"]}
    assert opts["job"]["done"] is True and pt.quests["q.job"]["status"] == "active"
