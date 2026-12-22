"""Audit 0.3.3 A02: a «deliver» goal with a place nobody bears (a typing error in the editor's free field, a character that
was renamed) passed the check as completable, while the engine answers ``too_far`` for ever: a required task without an end."""

from __future__ import annotations

import pytest

from app.game.engine import apply, build_catalog
from app.game.validate import validate_campaign

from .world_factory import make_world, map_def, npc, quest, scene, start

HALL = map_def(regions=[{"id": "shrine", "purpose": "area", "rects": [{"x": 4, "y": 2, "w": 2, "h": 1}]}])
KEY = {"id": "k", "ref": "key.iron", "cell": {"x": 2, "y": 1}}
ELDER = {"id": "elder", "ref": "npc.elder", "cell": {"x": 2, "y": 2}}


def world(area, *more):
    v = make_world([scene("s1", placements=[KEY, ELDER, *more]), scene("end", role="terminal", outcome="victory")], maps=[HALL],
                   extra_defs=[quest("q.d", "deliver", target="key.iron", area=area, optional=False, activation="initial"),
                               npc("npc.elder", [])], quests=[{"quest": "q.d"}],
                   transitions=[{"id": "win", "from_scene": "s1", "from_point": "out", "to_scene": "end", "to_point": "in",
                                 "two_way": False, "condition": {"quest_done": "q.d"}}])
    return v.model_copy(update={"campaign": v.campaign.model_copy(update={"start_point": "in"})})


def errors(v):
    return {i.code for i in validate_campaign(v.campaign, v.maps, build_catalog(v)) if i.level == "error"}


def deliver(v, x, y):
    pt, ctx, _ = start(v, mode="solo")
    ann = pt.characters["ann"]
    ann.inventory.append("key.iron")
    ann.pos.x, ann.pos.y = x, y
    out = apply(pt, {"type": "quest_deliver", "hero": "ann", "quest": "q.d"}, ctx)
    return out.ok


@pytest.mark.parametrize("area", ["nobody", "k", "s1"])
def test_a_place_nobody_bears_is_refused_by_the_check_as_by_the_engine(area):
    v = world(area)
    assert not any(deliver(v, x, y) for x, y in ((1, 2), (4, 2), (2, 1)))
    assert "quest_unreachable" in errors(v)


@pytest.mark.parametrize("area,cell", [("elder", (1, 2)), ("shrine", (4, 2)), (None, (8, 4))])
def test_a_character_a_region_and_no_place_at_all_are_accepted_by_both(area, cell):
    v = world(area)
    assert deliver(v, *cell) and errors(v) == set()
