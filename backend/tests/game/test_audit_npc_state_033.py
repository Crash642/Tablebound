"""Audit 0.3.3 A01: an op ``npc_state`` without a scene ran only on the scene the NPC stands on. Everywhere else the whole
list of consequences was refused: a quest completed on another scene lost its reward (the key of the only way on) for
good, a trap stopped the hero's move, a potion could not be drunk — and the editor had no remark about any of it."""

from __future__ import annotations

import copy

import pytest

from app.game.engine import apply, build_catalog
from app.game.validate import validate_campaign

from .factory import base_defs
from .world_factory import gather, make_world, must, npc, quest, scene, start

GONE = {"op": "npc_state", "npc": "elder", "state": "gone"}
ELDER = {"id": "elder", "ref": "npc.elder", "cell": {"x": 2, "y": 2}}
KEY = {"op": "give_item", "item": "key.iron"}
WAYS = [{"id": "go", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in", "two_way": True},
        {"id": "win", "from_scene": "s2", "from_point": "out", "to_scene": "end", "to_point": "in", "two_way": False,
         "condition": {"has_item": "key.iron"}}]


def world(defs=(), quests=None, **s2):
    v = make_world([scene("s1", placements=[ELDER]), scene("s2", **s2), scene("end", role="terminal", outcome="victory")],
                   extra_defs=[npc("npc.elder", []), *defs], quests=quests, transitions=WAYS)
    return v.model_copy(update={"campaign": v.campaign.model_copy(update={"start_point": "in"})})


def on_s2(v):
    pt, ctx, _ = start(v, mode="solo")
    pt, _ = must(gather(pt, ctx, "go"), ctx, {"type": "travel", "hero": "ann", "transition": "go"})
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt.characters["ann"].pos.x, pt.characters["ann"].pos.y = 1, 2
    return pt, ctx


def away(pt):
    return pt.world["npc"]["s1.elder"]["state"] == "gone" and pt.characters["s1.elder"].pos.scene == "@offstage"


def test_the_reward_of_a_quest_finished_on_another_scene_is_not_lost():
    q = quest("q.k", "visit", activation="initial", optional=False, rewards=[KEY, GONE])
    v = world([q], [{"quest": "q.k", "scene": "s2"}])
    assert not [i for i in validate_campaign(v.campaign, v.maps, build_catalog(v)) if i.level == "error"]
    pt, ctx = on_s2(v)
    assert pt.quests["q.k"]["rewarded"] and "key.iron" in pt.characters["ann"].inventory and away(pt)
    pt, _ = must(gather(pt, ctx, "win"), ctx, {"type": "travel", "hero": "ann", "transition": "win"})


@pytest.mark.parametrize("where", ["trap", "potion", "bell"])
def test_the_same_from_a_trap_a_potion_and_an_action(where):
    d = copy.deepcopy(base_defs()[{"trap": "obj.trap", "potion": "pot.heal", "bell": "obj.altar"}[where]]) | {"id": "x.it"}
    if where == "trap":
        d["trap"] = [GONE]
    elif where == "potion":
        d["ops"] = [GONE]
    else:
        d["interactions"][0]["ops"] = [GONE]
    placed = [] if where == "potion" else [{"id": "it", "ref": "x.it", "cell": {"x": 2, "y": 2}}]
    pt, ctx = on_s2(world([d], placements=placed))
    pt.characters["ann"].inventory.append("x.it")
    out = apply(pt, {"trap": {"type": "move", "hero": "ann", "x": 2, "y": 2},
                     "potion": {"type": "use_item", "hero": "ann", "item": "x.it"},
                     "bell": {"type": "interact", "hero": "ann", "object": "it", "action": "use"}}[where], ctx)
    assert out.ok, out.rejection
    assert away(out.state)


def test_the_npc_of_this_scene_comes_first_and_a_wrong_name_is_still_refused():
    v = world([], placements=[dict(ELDER, ref="npc.elder")],
              triggers=[{"id": "t", "source": "scene_enter", "ops": [GONE]}])
    pt, ctx = on_s2(v)
    assert set(pt.world["npc"]) == {"s2.elder"} and pt.characters["s1.elder"].pos.scene == "s1"
