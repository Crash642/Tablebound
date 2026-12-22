"""0.3.3, E1 — two shut exits, a spare key left behind a one-way passage, and the quest that gives the last one.

Before: ``quests._items_in_reach`` counted an item wherever it lies in the world. The spare key on the floor of a
scene the party can never return to «kept» the way out, so the game master could fail the quest whose reward was the
only key still obtainable, and both exits stayed shut for good.

Now the judgement walks from the place where the party stands (``app.game.prospects``). A loss is refused, before any
change, only when it is proved to take the last ending away; losing a part of the ways stays allowed; when the search
stops at its limit the loss is allowed and marked ``undecided``.
"""

from __future__ import annotations

import pytest

from app.game import prospects
from app.game.engine import Actor
from app.game.quests import abandon_status, gm_fail_status
from app.game.state import Playthrough
from app.game.views import gm_view, hero_view

from .test_audit_f17_f18 import KEY, LEVER, REWARD, at
from .test_reach_033 import BRASS, VAULT
from .world_factory import GM, hero, make_world, map_def, must, npc, quest, refuse, scene, start

ANN = Actor.player("ann")
REFUSED = {"allowed": False, "reason": "quest_required_for_ending"}
FREE = {"allowed": True, "reason": None}
POINTS = [{"id": "in", "kind": "entry", "cell": {"x": 1, "y": 2}}, {"id": "out", "kind": "exit", "cell": {"x": 9, "y": 2}},
          {"id": "out2", "kind": "exit", "cell": {"x": 9, "y": 0}}, {"id": "out3", "kind": "exit", "cell": {"x": 0, "y": 0}}]
SPARE = {"id": "spare", "ref": "key.gold", "cell": {"x": 4, "y": 4}}
LEVER_AT = {"id": "lever", "ref": "obj.lever", "cell": {"x": 2, "y": 2}}


def road(id_, frm, to, point="out", cond=None, two_way=False):
    return {"id": id_, "from_scene": frm, "from_point": point, "to_scene": to, "to_point": "in", "condition": cond or {},
            "two_way": two_way}


def world(*, back=False, cellar=(SPARE,), hall=(), extra_scenes=(), roads=(), quests=(), defs=(), other_ending=False,
          masks=None, by_quest=True):
    """cellar --(one way)--> hall; hall -> win_a (the quest is done) / win_b (holding the golden key)."""
    q = quest("q.key", "flag", flag="lever", activation="initial", rewards=REWARD)
    scenes = [scene("cellar", placements=list(cellar)), scene("hall", placements=[LEVER_AT, *hall]),
              scene("win_a", role="terminal", outcome="victory"), scene("win_b", role="terminal", outcome="victory"),
              *extra_scenes]
    tr = [road("down", "cellar", "hall", two_way=back), road("t_b", "hall", "win_b", "out2", {"has_item": "key.gold"}),
          *roads]
    if by_quest:
        tr.append(road("t_a", "hall", "win_a", "out", {"quest_done": "q.key"}))
    if other_ending:
        scenes.append(scene("home", role="terminal", outcome="neutral"))
        tr.append(road("t_home", "hall", "home", "out3"))
    v = make_world(scenes, maps=[map_def(points=POINTS), *[map_def(k, mask=m, points=POINTS) for k, m in (masks or {}).items()]],
                   extra_defs=[KEY, LEVER, q, *quests, *defs],
                   quests=[{"quest": "q.key"}, *[{"quest": x["id"]} for x in quests]], transitions=tr)
    return v.model_copy(update={"campaign": v.campaign.model_copy(update={"start_point": "in"})})


def in_hall(v, mode="gm", heroes=("ann",), take_spare=False):
    """The party walks from the cellar to the hall by the real commands (with or without the spare key)."""
    pt, ctx, _ = start(v, [hero(h) for h in heroes], mode="gm" if mode == "gm" else "no_gm")
    pt = pt.model_copy(deep=True)
    pt.pause = None
    if take_spare:
        pt = at(pt, "ann", 4, 3)
        pt, _ = must(pt, ctx, {"type": "take_item", "hero": "ann", "object": "spare"}, ANN)
    for h in heroes:
        pt = at(pt, h, 9, 2)
    pt = at(pt, "ann", 9, 2)
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "down"}, ANN)
    if pt.pause is not None:
        pt = pt.model_copy(deep=True)
        pt.pause = None
    assert pt.scene == "hall"
    return pt, ctx


# ====================================================================== the audit's story


def test_e1_the_game_master_cannot_fail_the_last_source_of_the_key():
    pt, ctx = in_hall(world())
    assert gm_fail_status(pt, ctx, "q.key") == REFUSED
    before = pt.model_dump_json()
    out = refuse(pt, ctx, {"type": "gm_quest_fail", "quest": "q.key"}, "quest_required_for_ending", GM)
    assert out.state is pt and pt.model_dump_json() == before and out.logs == []
    shown = next(q for q in gm_view(pt, ctx)["quests"] if q["id"] == "q.key")
    assert shown["gm_fail"] == REFUSED and shown["abandon"] == REFUSED


def test_e1_the_party_cannot_drop_it_without_a_game_master_either():
    pt, ctx = in_hall(world(), mode="no_gm")
    refuse(pt, ctx, {"type": "quest_abandon", "quest": "q.key"}, "quest_required_for_ending", ANN)
    assert pt.quests["q.key"]["status"] == "active"
    shown = next(q for q in hero_view(pt, ctx, "ann")["quests"] if q["id"] == "q.key")
    assert shown["abandon"] == REFUSED


def test_e1_a_saved_game_is_judged_the_same_after_loading_and_still_wins():
    pt, ctx = in_hall(world())
    pt = Playthrough.model_validate_json(pt.model_dump_json())
    refuse(pt, ctx, {"type": "gm_quest_fail", "quest": "q.key"}, "quest_required_for_ending", GM)
    pt = at(pt, "ann", 2, 3)
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "lever", "action": "pull"}, ANN)
    assert pt.quests["q.key"]["status"] == "done" and "key.gold" in pt.characters["ann"].inventory
    pt = at(pt, "ann", 9, 0)
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t_b"}, ANN)
    assert pt.outcome == "victory"


# ====================================================================== controls: the loss stays allowed


def test_e1_control_the_spare_key_was_taken_along():
    pt, ctx = in_hall(world(), take_spare=True)
    assert gm_fail_status(pt, ctx, "q.key") == FREE
    pt, _ = must(pt, ctx, {"type": "gm_quest_fail", "quest": "q.key"}, GM)
    pt = at(pt, "ann", 9, 0)
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t_b"}, ANN)
    assert pt.outcome == "victory"                          # the way that was promised is really there


def test_e1_control_there_is_a_way_back_to_the_spare_key():
    pt, ctx = in_hall(world(back=True))
    assert gm_fail_status(pt, ctx, "q.key") == FREE
    pt, ctx = in_hall(world(back=True), mode="no_gm")
    pt, _ = must(pt, ctx, {"type": "quest_abandon", "quest": "q.key"}, ANN)
    assert pt.quests["q.key"]["status"] == "abandoned"


def test_e1_control_before_the_one_way_passage_the_key_still_lies_ahead():
    v = world()
    pt, ctx, _ = start(v, [hero("ann")], mode="gm")
    assert pt.scene == "cellar" and gm_fail_status(pt, ctx, "q.key") == FREE


def test_e1_control_another_ending_remains():
    pt, ctx = in_hall(world(other_ending=True))
    assert gm_fail_status(pt, ctx, "q.key") == FREE


def test_e1_losing_a_part_of_the_ways_is_allowed():
    """Two quests each open an exit of their own: either may be lost, the second one then no longer."""
    other = quest("q.other", "flag", flag="lever", activation="initial")
    v = world(quests=[other], roads=[road("t_c", "hall", "win_a", "out3", {"quest_done": "q.other"})])
    pt, ctx = in_hall(v)
    assert gm_fail_status(pt, ctx, "q.key") == FREE and gm_fail_status(pt, ctx, "q.other") == FREE
    pt, _ = must(pt, ctx, {"type": "gm_quest_fail", "quest": "q.key"}, GM)
    refuse(pt, ctx, {"type": "gm_quest_fail", "quest": "q.other"}, "quest_required_for_ending", GM)


# ====================================================================== what lies where


def test_e1_a_spare_key_in_a_chest_nobody_can_open_is_no_key():
    chest = {"id": "chest", "ref": "obj.vault", "cell": {"x": 4, "y": 4}, "contents": ["key.gold"]}
    pt, ctx = in_hall(world(cellar=(), hall=(chest,), defs=[VAULT, *BRASS]))
    assert gm_fail_status(pt, ctx, "q.key") == REFUSED
    brass = {"id": "brass", "ref": "key.brass", "cell": {"x": 3, "y": 4}}
    pt, ctx = in_hall(world(cellar=(), hall=(chest, brass), defs=[VAULT, *BRASS]))
    assert gm_fail_status(pt, ctx, "q.key") == FREE


WALLED = ["..........", "...####...", "......#...", "...####...", "..........", ".........."]


def test_e1_a_spare_key_behind_a_door_for_good_is_no_key():
    from .test_audit_f16 import KEYDOOR
    door = {"id": "door", "ref": "obj.keydoor", "cell": {"x": 3, "y": 2}}
    key = {"id": "inside", "ref": "key.gold", "cell": {"x": 4, "y": 2}}
    v = world(cellar=(), masks={"map.vault": WALLED}, defs=[KEYDOOR])
    hall = v.campaign.scenes[1].model_dump(mode="json")
    for extra, want in (((), REFUSED), (({"id": "iron", "ref": "key.iron", "cell": {"x": 1, "y": 4}},), FREE)):
        lever = {**LEVER_AT, "cell": {"x": 1, "y": 3}}
        scenes = [s.model_dump(mode="json") for s in v.campaign.scenes]
        scenes[1] = {**hall, "map_id": "map.vault", "placements": [lever, door, key, *extra]}
        camp = type(v.campaign).model_validate({**v.campaign.model_dump(mode="json"), "scenes": scenes})
        pt, ctx = in_hall(v.model_copy(update={"campaign": camp}))
        assert gm_fail_status(pt, ctx, "q.key") == want, extra


def test_e1_a_key_ahead_counts_only_for_exits_ahead():
    """One more passage without return leads to a spare key; the exit it opens stayed in the hall."""
    side = scene("side", placements=[{"id": "far", "ref": "key.gold", "cell": {"x": 4, "y": 4}}])
    to_side = road("t_side", "hall", "side", "out3")
    pt, ctx = in_hall(world(cellar=(), extra_scenes=(side,), roads=(to_side,)))
    assert gm_fail_status(pt, ctx, "q.key") == REFUSED
    onward = road("t_on", "side", "win_b", "out2", {"has_item": "key.gold"})
    pt, ctx = in_hall(world(cellar=(), extra_scenes=(side,), roads=(to_side, onward)))
    assert gm_fail_status(pt, ctx, "q.key") == FREE


def test_e1_two_one_way_branches_with_half_of_the_answer_each():
    halves = [{"id": f"half.{x}", "kind": "item", "name": f"Half {x}"} for x in "ab"]
    left = scene("left", placements=[{"id": "ha", "ref": "half.a", "cell": {"x": 4, "y": 4}}])
    right = scene("right", placements=[{"id": "hb", "ref": "half.b", "cell": {"x": 4, "y": 4}}])
    last = scene("last")
    roads = [road("l", "hall", "left", "out2"), road("r", "hall", "right", "out3"),
             road("l2", "left", "last", "out"), road("r2", "right", "last", "out")]
    gate = [road("g1", "last", "gate", "out", {"has_item": "half.a"}), road("g2", "gate", "win_a", "out", {"has_item": "half.b"})]
    v = world(cellar=(), extra_scenes=(left, right, last, scene("gate")), roads=[*roads, *gate], defs=halves)
    pt, ctx = in_hall(v)
    assert gm_fail_status(pt, ctx, "q.key") == REFUSED      # whichever way they go, one half stays behind
    v = world(cellar=(), extra_scenes=(left, right, last, scene("gate")), defs=halves,
              roads=[*[{**r, "two_way": True} for r in roads], *gate])
    pt, ctx = in_hall(v)
    assert gm_fail_status(pt, ctx, "q.key") == FREE         # with a way back both can be collected


def _talker(cond=None):
    return [npc("npc.smith", ["dlg.smith"], campaign_bound=True),
            {"id": "dlg.smith", "kind": "dialogue", "name": "Smith", "start": "a", "nodes": [
                {"id": "a", "speaker": "Smith", "text": "A key?", "options": [{"id": "ask", "text": "Yes", "condition": cond or {},
                                                           "ops": [{"op": "give_item", "item": "key.gold"}]}]}]}]


def test_e1_a_gift_of_someone_left_behind_or_fallen_is_no_gift():
    smith = {"id": "smith", "ref": "npc.smith", "cell": {"x": 4, "y": 4}}
    pt, ctx = in_hall(world(cellar=(smith,), defs=_talker()))
    assert gm_fail_status(pt, ctx, "q.key") == REFUSED
    pt, ctx = in_hall(world(cellar=(), hall=(smith,), defs=_talker()))
    assert gm_fail_status(pt, ctx, "q.key") == FREE
    gone = pt.model_copy(deep=True)
    gone.characters["hall.smith"].alive = False
    assert gm_fail_status(gone, ctx, "q.key") == REFUSED
    told = pt.model_copy(deep=True)
    told.world.setdefault("dialogue", {}).setdefault("granted", []).append("hall.smith|dlg.smith|ask")
    assert gm_fail_status(told, ctx, "q.key") == REFUSED    # the gift was given (and spent) already


def test_e1_a_quest_whose_task_stayed_behind_gives_no_reward():
    errand = quest("q.errand", "visit", area="cellar", activation="trigger", rewards=REWARD)
    begin = {"id": "begin", "source": "scene_enter", "ops": [{"op": "start_quest", "quest": "q.errand"}]}
    for back, want in ((False, REFUSED), (True, FREE)):
        v = world(cellar=(), quests=[errand], back=back)
        scenes = [s.model_dump(mode="json") for s in v.campaign.scenes]
        scenes[1]["triggers"] = [begin]
        camp = type(v.campaign).model_validate({**v.campaign.model_dump(mode="json"), "scenes": scenes})
        pt, ctx = in_hall(v.model_copy(update={"campaign": camp}))
        assert pt.quests["q.errand"]["status"] == "active"
        assert gm_fail_status(pt, ctx, "q.key") == want, back


# ====================================================================== the limit of the search is not a proof


def test_e1_a_search_that_stops_at_its_limit_never_forbids(monkeypatch):
    pt, ctx = in_hall(world())
    monkeypatch.setattr(prospects, "MAX_STEPS", 0)
    prospects._ANSWERS.clear()
    try:
        assert prospects.ending_ahead(pt, ctx) is None
        assert gm_fail_status(pt, ctx, "q.key") == {"allowed": True, "reason": None, "undecided": True}
        assert abandon_status(pt, ctx, "q.key") == {"allowed": True, "reason": None, "undecided": True}
        must(pt, ctx, {"type": "gm_quest_fail", "quest": "q.key"}, GM)
    finally:
        prospects._ANSWERS.clear()


def test_e1_the_old_protection_does_not_need_the_search(monkeypatch):
    """Where the whole-world rule already proves the loss, the limit of the walk changes nothing."""
    pt, ctx = in_hall(world(cellar=()))
    monkeypatch.setattr(prospects, "MAX_STEPS", 0)
    prospects._ANSWERS.clear()
    try:
        assert gm_fail_status(pt, ctx, "q.key") == REFUSED
    finally:
        prospects._ANSWERS.clear()


def test_e1_one_state_is_judged_once():
    pt, ctx = in_hall(world())
    prospects._ANSWERS.clear()
    gm_view(pt, ctx)
    n = len(prospects._ANSWERS)
    for _ in range(3):
        gm_view(pt, ctx)
    assert len(prospects._ANSWERS) == n and n <= 2


@pytest.mark.parametrize("cid", ["shadow_kingdom"])
def test_e1_the_shipped_story_has_an_ending_ahead_from_the_start(cid):
    from app.game.builtin_campaigns import load_builtin, publish_builtin

    from .campaign_driver import template_hero
    pt, ctx, _ = start(publish_builtin(load_builtin(cid)), [template_hero("ann", "hero_template.warrior.veteran")], mode="gm")
    assert prospects.ending_ahead(pt, ctx) is True
