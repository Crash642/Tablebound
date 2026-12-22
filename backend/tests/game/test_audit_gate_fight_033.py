"""Audit 0.3.3 A05: a foe behind a gate that only something in ANOTHER scene opens (a lever's flag, a finished quest, a
characteristic nobody has) held the party in combat for ever: nobody could strike anybody, and the exit to that other
scene answered ``combat_in_progress``."""

from __future__ import annotations

import pytest

from .world_factory import gather, make_world, map_def, must, quest, refuse, scene, start

HALL = map_def("map.two", mask=["##########", "#...#....#", "..........", "#...#....#", "##########"],
               points=[{"id": "in", "kind": "entry", "cell": {"x": 3, "y": 2}},
                       {"id": "back", "kind": "exit", "cell": {"x": 0, "y": 2}}])
SIDE = [{"id": "side", "from_scene": "s1", "from_point": "back", "to_scene": "s2", "to_point": "in", "two_way": True}]
LEVER = {"id": "obj.lever", "kind": "world_object", "name": "Lever", "subtype": "story_object",
         "interactions": [{"action": "use", "ops": [{"op": "set_flag", "flag": "gate.open"}]}]}


def world(condition, here=(), there=(), defs=(), quests=None):
    gate = {"id": "obj.gate", "kind": "world_object", "name": "Gate", "subtype": "door", "states": ["closed", "open"],
            "initial_state": "closed", "blocks_movement": {"closed": True, "open": False},
            "interactions": [{"action": "open", "from_states": ["closed"], "to_state": "open", "condition": condition}]}
    return make_world([scene("s1", "map.two", placements=[
        {"id": "gate", "ref": "obj.gate", "cell": {"x": 4, "y": 2}}, {"id": "gob", "ref": "en.goblin", "cell": {"x": 5, "y": 2}}, *here]),
        scene("s2", placements=list(there))], maps=[HALL, map_def()], extra_defs=[gate, LEVER, *defs], transitions=SIDE,
        quests=quests)


FAR = {"id": "lever", "ref": "obj.lever", "cell": {"x": 2, "y": 2}}


def travel(pt, ctx):
    pt, _ = must(gather(pt, ctx, "side"), ctx, {"type": "travel", "hero": "ann", "transition": "side"})
    return must(pt, ctx, {"type": "end_turn", "hero": "ann"})[0]


@pytest.mark.parametrize("condition", [{"flag": "gate.open"}, {"flags_all": ["gate.open"]}, {"quest_done": "q.far"},
                                       {"stat_at_least": {"strength": 6}}])
def test_a_gate_that_opens_only_from_elsewhere_does_not_hold_the_party(condition):
    q = quest("q.far", "interact", target="obj.lever", activation="initial")
    pt, ctx, _ = start(world(condition, there=[FAR], defs=[q], quests=[{"quest": "q.far", "scene": "s2"}]), mode="solo")
    assert pt.characters["s1.gob"].engaged and not pt.combat
    pt = travel(pt, ctx)
    assert pt.scene == "s2"
    if "stat_at_least" in condition:
        return
    pt.characters["ann"].pos.x, pt.characters["ann"].pos.y = 1, 2
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "lever", "action": "use"})
    pt = travel(pt, ctx)
    assert pt.scene == "s1" and pt.combat                    # now the gate can be opened: the fight is on again
    refuse(gather(pt, ctx, "side"), ctx, {"type": "travel", "hero": "ann", "transition": "side"}, "combat_in_progress")


def test_a_lever_on_this_side_keeps_the_fight():
    pt, _, _ = start(world({"flag": "gate.open"}, here=[dict(FAR, cell={"x": 2, "y": 1})]), mode="solo")
    assert pt.combat


def test_a_lever_behind_the_gate_itself_does_not():
    pt, _, _ = start(world({"flag": "gate.open"}, here=[dict(FAR, cell={"x": 7, "y": 1})]), mode="solo")
    assert not pt.combat
