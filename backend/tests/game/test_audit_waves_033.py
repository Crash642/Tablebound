"""0.3.3 audit A11: a story step refused only because the scene is full at that moment (the first wave still stands) is
not lost with the key it gives: its occasion does not come twice, so it waits for room. The real engine, ordinary
commands; the first wave is removed as a won fight removes it."""

from __future__ import annotations

import json

from app.game.state import Playthrough

from .world_factory import hero, make_world, must, scene, start

WAVE = {"op": "spawn_encounter", "encounter": "enc.pack"}
KEY = {"op": "give_item", "item": "key.iron"}
BELL = {"id": "obj.bell", "kind": "world_object", "name": "Bell", "subtype": "story_object",
        "interactions": [{"action": "use", "ops": [{"op": "set_flag", "flag": "rang"}]}]}


def world(second: list[dict]):
    return make_world([scene("s1", placements=[{"id": "bell", "ref": "obj.bell", "cell": {"x": 2, "y": 2}},
                                               {"id": "gong", "ref": "obj.bell", "cell": {"x": 2, "y": 3}}],
                             triggers=[{"id": "t1", "source": "scene_enter", "ops": [WAVE]}, *second])],
                      extra_defs=[BELL])


BY_FLAG = world([{"id": "t2", "source": "flag", "condition": {"flag": "rang"}, "ops": [WAVE, KEY]}])


def ring(v):
    """The first wave stands when the bell calls for the second."""
    pt, ctx, _ = start(v, [hero("ann")], mode="solo")
    assert len(pt.enemies()) == 2
    pt.characters["ann"].hp = pt.characters["ann"].max_hp = 200                      # the enemies are not the subject
    pt.characters["ann"].pos.x, pt.characters["ann"].pos.y = 1, 2
    pt.turn.active = "ann"
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "bell", "action": "use"})
    return pt, ctx, out


def win(pt):
    for c in pt.enemies():
        c.alive, c.hp = False, 0


def turn(pt, ctx):
    return must(pt, ctx, {"type": "end_turn", "hero": "ann"})


def standing(pt):
    return [c.id for c in pt.enemies() if c.alive]


def test_the_second_wave_and_its_key_come_when_the_first_has_fallen():
    pt, ctx, _ = ring(BY_FLAG)
    assert "key.iron" not in pt.characters["ann"].inventory and len(standing(pt)) == 2
    pt = Playthrough.model_validate(json.loads(pt.model_dump_json()))          # saved and loaded in between
    win(pt)
    pt, _ = turn(pt, ctx)
    assert len(standing(pt)) == 2 and pt.characters["ann"].inventory.count("key.iron") == 1
    pt, _ = turn(pt, ctx)
    assert pt.combat                                                           # noticed by the usual rule: a real fight
    win(pt)
    for _ in range(3):
        pt, _ = turn(pt, ctx)
    assert standing(pt) == [] and pt.characters["ann"].inventory.count("key.iron") == 1      # once only


def test_it_does_not_come_while_the_first_wave_stands_and_is_not_repeated_in_the_log():
    pt, ctx, out = ring(BY_FLAG)
    assert [e.data["reason"] for e in out.logs if e.kind == "world_refused"] == ["spawn_limit"]
    pt, out = turn(pt, ctx)
    assert len(standing(pt)) == 2 and "key.iron" not in pt.characters["ann"].inventory
    assert not [e for e in out.logs if e.kind == "world_refused"]


def test_it_does_not_come_when_its_condition_no_longer_holds():
    pt, ctx, _ = ring(BY_FLAG)
    win(pt)
    pt.flags["rang"] = False
    pt, _ = turn(pt, ctx)
    assert standing(pt) == [] and "key.iron" not in pt.characters["ann"].inventory


def test_a_repeatable_step_that_found_room_by_itself_is_not_made_a_second_time():
    v = world([{"id": "t2", "source": "flag", "once": False, "condition": {"flag": "rang"}, "ops": [WAVE, KEY]}])
    pt, ctx, _ = ring(v)                                                        # refused: it waits
    win(pt)
    pt.characters["ann"].pos.x, pt.characters["ann"].pos.y = 1, 2
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "gong", "action": "use"})      # rung again
    for _ in range(3):
        win(pt)
        pt, _ = turn(pt, ctx)
    assert pt.characters["ann"].inventory.count("key.iron") == 1 and standing(pt) == []
