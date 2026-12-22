"""Audit 0.3.3 A10: after a group of helpers (characters, not enemies) had come to a scene, no other group could come there:
«duplicate character id». The step of the story that calls the fight was refused for ever, with its flag and its key."""

from __future__ import annotations

import pytest

from app.game.engine import apply

from .world_factory import make_world, map_def, npc, scene, start

FOLK = {"id": "enc.folk", "kind": "encounter", "name": "Folk", "members": [{"ref": "npc.villager", "count": 2}]}
BELL = {"id": "obj.bell", "kind": "world_object", "name": "Bell", "subtype": "story_object",
        "interactions": [{"action": "use", "ops": [{"op": "set_flag", "flag": "rang"}]}]}


@pytest.mark.parametrize("second", ["enc.pack", "enc.folk"])
def test_a_story_fight_begins_where_helpers_have_come_before(second):
    ops = [{"op": "spawn_encounter", "encounter": second}, {"op": "give_item", "item": "key.iron"}]
    v = make_world([scene("s1", "map.big", placements=[{"id": "bell", "ref": "obj.bell", "cell": {"x": 2, "y": 2}}], triggers=[
        {"id": "come", "source": "scene_enter", "ops": [{"op": "spawn_encounter", "encounter": "enc.folk"}]},
        {"id": "rang", "source": "flag", "condition": {"flag": "rang"}, "ops": ops}])],
        maps=[map_def("map.big", mask=["." * 20] * 14)], extra_defs=[FOLK, BELL, npc("npc.villager", [])])
    pt, ctx, _ = start(v, mode="solo")
    before = {c.id for c in pt.characters.values() if c.side == "npc"}
    assert len(before) == 2
    out = apply(pt, {"type": "interact", "hero": "ann", "object": "bell", "action": "use"}, ctx)
    assert out.ok, out.rejection
    pt = out.state
    assert pt.flags["rang"] and "key.iron" in pt.characters["ann"].inventory
    assert len(pt.characters) == 5 and before < set(pt.characters) and pt.combat == (second == "enc.pack")
