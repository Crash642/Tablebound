"""0.3.3: a story step called when there is no free cell for those it brings (a closet full of heroes) waits for room like
one refused by the limit of the scene (test_audit_waves_033): its occasion does not come twice, the key would be lost."""

from __future__ import annotations

from .test_audit_waves_033 import BELL, KEY, WAVE, standing
from .world_factory import hero, make_world, map_def, must, scene, start

CLOSET = ["#######", "#.#...#", "#.#...#", "#.#...#", "#######"]      # three cells behind a wall, and a hall


def test_the_step_comes_when_there_is_a_place_for_it():
    v = make_world([scene("s1", placements=[{"id": "bell", "ref": "obj.bell", "cell": {"x": 1, "y": 2}}],
                          triggers=[{"id": "t2", "source": "flag", "condition": {"flag": "rang"}, "ops": [WAVE, KEY]}])],
                   extra_defs=[BELL], maps=[map_def(mask=CLOSET, points=[{"id": "in", "kind": "entry", "cell": {"x": 1, "y": 1}},
                                                                         {"id": "out", "kind": "exit", "cell": {"x": 5, "y": 2}}])])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="solo")
    ann, bob = pt.characters["ann"], pt.characters["bob"]
    for h in (ann, bob):
        h.hp = h.max_hp = 200
    ann.pos.x, ann.pos.y, bob.pos.x, bob.pos.y = 1, 1, 1, 3
    pt.turn.active = "ann"
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "bell", "action": "use"})
    assert [e.data["reason"] for e in out.logs if e.kind == "world_refused"] == ["no_space"] and standing(pt) == []
    pt.characters["bob"].pos.x, pt.characters["bob"].pos.y = 4, 2                 # one of them has left the closet
    for _ in range(3):
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": pt.turn.active})
    assert len(standing(pt)) == 2
    assert sum(c.inventory.count("key.iron") for c in pt.characters.values()) == 1
