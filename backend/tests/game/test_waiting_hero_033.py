"""0.3.3: a story step that waits for room (test_audit_waves_033) belongs to the hero whose doing it was: the guard that
stood in its way may fall in the turn of another one, who does not carry what the step asks for."""

from __future__ import annotations

import pytest

from .test_audit_waves_033 import KEY, WAVE, standing, win, world
from .world_factory import hero, must, start


@pytest.mark.parametrize("need", [{"has_item": "pot.heal"}, {"stat_at_least": {"strength": 4}}])
def test_the_step_waits_for_the_hero_it_was_meant_for(need):
    v = world([{"id": "t2", "source": "flag", "condition": {"flag": "rang", **need}, "ops": [WAVE, KEY]}])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="solo")
    ann, bob = pt.characters["ann"], pt.characters["bob"]
    ann.inventory.append("pot.heal")
    ann.base_stats["strength"], bob.base_stats["strength"] = 4, 0
    for h in (ann, bob):
        h.hp = h.max_hp = 200
    ann.pos.x, ann.pos.y = 1, 2
    pt.turn.active = "ann"
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "bell", "action": "use"})
    assert pt.world["triggers"]["waiting"] == ["s1:t2"]
    if pt.turn.active == "ann":
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.turn.active == "bob"
    win(pt)                                                                  # the last guard falls in the turn of bob
    for _ in range(4):
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": pt.turn.active})
        got = [h for h in ("ann", "bob") if "key.iron" in pt.characters[h].inventory]
        if got:
            break
    assert got == ["ann"], (got, pt.world["triggers"])
