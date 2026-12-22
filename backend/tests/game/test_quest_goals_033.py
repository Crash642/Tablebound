"""0.3.3 E3 — two goals an author can choose in the Workshop, the check approved and the game never counted.

«Visit» with the scene chosen in the campaign's list of quests (the only place the interface offers): the check looked
at that scene, the engine only at the goal's own area code, so a required quest of this kind could never be done.
«Deliver»: the command existed, no screen sent it; the hero's view now says whether the thing can be handed over here.
"""

from __future__ import annotations

from app.game.engine import build_catalog
from app.game.validate import validate_campaign
from app.game.views import hero_view

from .world_factory import hero, make_world, map_def, must, npc, quest, refuse, scene, start

ROAD = [{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"}]
DESK = [{"id": "desk", "purpose": "area", "rects": [{"x": 3, "y": 2, "w": 1, "h": 1}]}]


def visit_world(q, bound, **kw):
    return make_world([scene("s1", **kw), scene("s2", role="terminal", outcome="victory")], extra_defs=[q],
                      quests=[{"quest": q["id"], "scene": bound}], transitions=ROAD)


def go_to_s2(pt, ctx):
    for x in (5, 8):
        pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": x, "y": 2})
        if x == 5:
            pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"})
    return pt


def errors(v):
    return [i.code for i in validate_campaign(v.campaign, v.maps, build_catalog(v)) if i.level == "error"]


def test_visiting_the_scene_chosen_in_the_campaign_completes_the_quest():
    v = visit_world(quest("q.go", "visit", activation="initial", optional=False), "s2")
    assert "quest_unreachable" not in errors(v)                  # what the author was told
    pt, ctx, _ = start(v, mode="solo")
    assert pt.quests["q.go"]["status"] == "active"
    assert go_to_s2(pt, ctx).quests["q.go"]["status"] == "done"  # what the game did not do


def test_a_visit_to_the_place_the_party_already_stands_in_counts_at_once():
    trigger = {"id": "tr", "source": "area", "area": [{"x": 2, "y": 2, "w": 1, "h": 1}],
               "ops": [{"op": "start_quest", "quest": "q.here"}]}
    v = visit_world(quest("q.here", "visit", optional=False), "s1", triggers=[trigger])
    pt, ctx, _ = start(v, mode="solo")
    assert "q.here" not in pt.quests
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 2, "y": 2})
    assert pt.quests["q.here"]["status"] == "done"


def test_another_scene_and_a_goal_with_its_own_code_are_not_mixed_up():
    v = visit_world(quest("q.go", "visit", activation="initial"), "s1")
    pt, ctx, _ = start(v, mode="solo")
    assert pt.quests["q.go"]["status"] == "done"                 # bound to the first scene: entered at the start
    v = visit_world(quest("q.own", "visit", area="s2", activation="initial"), "s1")
    pt, ctx, _ = start(v, mode="solo")
    assert pt.quests["q.own"]["status"] == "active"              # the goal's own code decides, not the binding
    v = visit_world(quest("q.none", "visit", activation="initial"), None)
    pt, ctx, _ = start(v, mode="solo")
    assert go_to_s2(pt, ctx).quests["q.none"]["status"] == "active"      # no place at all: nothing to count (the check says so)


def test_the_view_says_whether_the_thing_can_be_handed_over_by_the_rule_of_the_command():
    q = quest("q.post", "deliver", target="key.iron", area="desk", activation="initial")
    v = make_world(extra_defs=[q], quests=[{"quest": "q.post"}], maps=[map_def(regions=DESK)])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="no_gm")

    def told(state, who="ann"):
        return next(x for x in hero_view(state, ctx, who)["quests"] if x["id"] == "q.post")["deliver_by"]

    assert told(pt) == {"ann": {"allowed": False, "reason": "no_item"}}
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("key.iron")
    assert told(pt) == {"ann": {"allowed": False, "reason": "too_far"}}
    refuse(pt, ctx, {"type": "quest_deliver", "hero": "ann", "quest": "q.post"}, "too_far")
    assert told(pt, "bob") == {"bob": {"allowed": False, "reason": "no_item"}}       # nothing about a companion's bag
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert told(pt) == {"ann": {"allowed": True, "reason": None}}
    pt, _ = must(pt, ctx, {"type": "quest_deliver", "hero": "ann", "quest": "q.post"})
    done = next(x for x in hero_view(pt, ctx, "ann")["quests"] if x["id"] == "q.post")
    assert done["status"] == "done" and "deliver_by" not in done


def test_handing_over_to_a_character_of_the_scene():
    q = quest("q.gift", "deliver", target="key.iron", area="elder", activation="initial")
    v = make_world([scene("s1", placements=[{"id": "elder", "ref": "npc.elder", "cell": {"x": 4, "y": 2}}])],
                   extra_defs=[q, npc("npc.elder", [])], quests=[{"quest": "q.gift"}])
    pt, ctx, _ = start(v, mode="solo")
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("key.iron")
    refuse(pt, ctx, {"type": "quest_deliver", "hero": "ann", "quest": "q.gift"}, "too_far")
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    pt, _ = must(pt, ctx, {"type": "quest_deliver", "hero": "ann", "quest": "q.gift"})
    assert pt.quests["q.gift"]["status"] == "done"
