"""Re-audit of 5b9ff77 (Astra, 2026-12-19): F17 (P0 for authored campaigns) and F18 (P1).

F17 — a quest whose reward is the only key: one exit needs the quest done, the other the key. Failing the quest
      (GM, a hero dropping it, a failed physical challenge) closes both exits for good. The engine must refuse the
      failure BEFORE any mutation (same state object). A key really obtainable elsewhere (a chest, a second giver)
      or an independent ending keeps the failure allowed. Indirect (a quest that collects the key) and cyclic
      dependencies are judged the same way.
F18 — the validator must accept a route whose only working exit needs the reward item: completing a quest in the
      search hands over its rewards (the same consequence the engine applies). A reward that cannot be obtained
      (no reward, a quest that can never be completed) is not counted as received.
"""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import load_builtin, publish_builtin, validate_builtin
from app.game.engine import Actor, build_catalog
from app.game.quests import gm_fail_status
from app.game.validate import validate_campaign
from app.game.views import gm_view, hero_view

from .campaign_driver import template_hero
from .world_factory import GM, hero, make_world, map_def, must, quest, refuse, scene, start

ANN = Actor.player("ann")
KEY = {"id": "key.gold", "kind": "item", "name": "Golden key"}
LEVER = {"id": "obj.lever", "kind": "world_object", "name": "Lever", "subtype": "mechanism",
         "states": ["up", "down"], "initial_state": "up",
         "interactions": [{"action": "pull", "from_states": ["up"], "to_state": "down",
                           "ops": [{"op": "set_flag", "flag": "lever"}]}]}
CHEST = {"id": "obj.box", "kind": "world_object", "name": "Box", "subtype": "container",
         "states": ["closed", "open"], "initial_state": "closed",
         "interactions": [{"action": "open", "from_states": ["closed"], "to_state": "open"}]}
POINTS = [{"id": "in", "kind": "entry", "cell": {"x": 1, "y": 2}},
          {"id": "out", "kind": "exit", "cell": {"x": 9, "y": 2}},
          {"id": "out2", "kind": "exit", "cell": {"x": 9, "y": 0}},
          {"id": "out3", "kind": "exit", "cell": {"x": 0, "y": 0}}]
REWARD = [{"op": "give_item", "item": "key.gold"}]


def _t(id_, to, frm="out", cond=None):
    return {"id": id_, "from_scene": "s1", "from_point": frm, "to_scene": to, "to_point": "in",
            "condition": cond or {}, "two_way": False}


def world(*, by_quest=True, by_key=True, chest_key=False, neutral_exit=False, quests=None, extra_tr=None,
          reward=None, objective=None):
    """s1 (lever at 2,2) -> win_a (q.key done) / win_b (holding key.gold); q.key = pull the lever, reward the key."""
    obj = dict(objective or {"otype": "flag", "flag": "lever"})
    q = quest("q.key", obj.pop("otype"), activation="initial", optional=True,
              rewards=REWARD if reward is None else reward, **obj)
    placements = [{"id": "lever", "ref": "obj.lever", "cell": {"x": 2, "y": 2}}]
    if chest_key:
        placements.append({"id": "box", "ref": "obj.box", "cell": {"x": 3, "y": 3}, "contents": ["key.gold"]})
    scenes = [scene("s1", placements=placements), scene("win_a", role="terminal", outcome="victory"),
              scene("win_b", role="terminal", outcome="victory")]
    tr = []
    if by_quest:
        tr.append(_t("t_a", "win_a", "out", {"quest_done": "q.key"}))
    if by_key:
        tr.append(_t("t_b", "win_b", "out2", {"has_item": "key.gold"}))
    if neutral_exit:
        scenes.append(scene("home", role="terminal", outcome="neutral"))
        tr.append(_t("t_home", "home", "out3"))
    tr += extra_tr or []
    v = make_world(scenes, maps=[map_def(points=POINTS)], extra_defs=[KEY, LEVER, CHEST, q, *(quests or [])],
                   quests=[{"quest": "q.key"}] + [{"quest": x["id"]} for x in quests or []], transitions=tr)
    return v.model_copy(update={"campaign": v.campaign.model_copy(update={"start_point": "in"})})


def game(v, mode="gm", heroes=("ann",)):
    pt, ctx, _ = start(v, [hero(h) for h in heroes], mode=mode)
    pt = pt.model_copy(deep=True)
    pt.pause = None
    return pt, ctx


def at(pt, hid, x, y):
    pt = pt.model_copy(deep=True)
    c = pt.characters[hid]
    c.pos = c.pos.model_copy(update={"x": x, "y": y})
    pt.turn.side, pt.turn.active, pt.turn.acted, pt.turn.movement_left = "heroes", hid, False, 5
    ss = pt.scenes[pt.scene]
    ss.explored = ["1" * len(row) for row in ss.explored]
    return pt


def pull_and_leave(pt, ctx, transition, point):
    pt = at(pt, "ann", 2, 3)
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "lever", "action": "pull"}, ANN)
    x, y = {"out": (9, 2), "out2": (9, 0), "out3": (0, 0)}[point]
    pt = at(pt, "ann", x, y)
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": transition}, ANN)
    return pt


# ====================================================================== F17: the engine refuses the dead end


def test_f17_positive_control_each_exit_alone_wins_after_the_lever():
    v = world()
    for tr, pnt in (("t_a", "out"), ("t_b", "out2")):
        pt, ctx = game(v)
        end = pull_and_leave(pt, ctx, tr, pnt)
        assert end.outcome == "victory", tr
        assert end.quests["q.key"]["status"] == "done"


def test_f17_gm_cannot_fail_the_quest_both_exits_depend_on():
    pt, ctx = game(world())
    assert gm_fail_status(pt, ctx, "q.key") == {"allowed": False, "reason": "quest_required_for_ending"}
    out = refuse(pt, ctx, {"type": "gm_quest_fail", "quest": "q.key"}, "quest_required_for_ending", GM)
    assert out.state is pt and pt.quests["q.key"]["status"] == "active"
    q = next(q for q in gm_view(pt, ctx)["quests"] if q["id"] == "q.key")
    assert q["gm_fail"] == {"allowed": False, "reason": "quest_required_for_ending"}


def test_f17_a_hero_cannot_drop_it_either():
    pt, ctx = game(world(), mode="no_gm")
    refuse(pt, ctx, {"type": "quest_abandon", "quest": "q.key"}, "quest_required_for_ending", ANN)
    hv = {q["id"]: q for q in hero_view(pt, ctx, "ann")["quests"]}
    assert hv["q.key"]["abandon"] == {"allowed": False, "reason": "quest_required_for_ending"}


def test_f17_a_failed_physical_challenge_reopens_instead_of_failing():
    v = world(objective={"otype": "real_world", "instruction": "Sing a song."})
    pt, ctx = game(v, heroes=("ann", "bob"))
    pt, out = must(pt, ctx, {"type": "challenge_vote", "challenge": "ch-1", "judge": None, "verdict": False}, GM)
    assert pt.quests["q.key"]["status"] == "active"
    assert "quest_fail_refused" in [e.kind for e in out.logs]


def test_f17_a_key_really_in_a_chest_allows_the_failure_and_wins():
    pt, ctx = game(world(chest_key=True))
    assert gm_fail_status(pt, ctx, "q.key") == {"allowed": True, "reason": None}
    pt, _ = must(pt, ctx, {"type": "gm_quest_fail", "quest": "q.key"}, GM)
    assert pt.quests["q.key"]["status"] == "failed"
    pt = at(pt, "ann", 3, 2)
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "box", "action": "open"}, ANN)
    if "key.gold" not in pt.characters["ann"].inventory:
        pt, _ = must(pt, ctx, {"type": "take_item", "hero": "ann", "object": "box"}, ANN)
    assert "key.gold" in pt.characters["ann"].inventory
    pt = at(pt, "ann", 9, 0)
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t_b"}, ANN)
    assert pt.outcome == "victory"


def test_f17_a_chest_already_emptied_no_longer_counts():
    pt, ctx = game(world(chest_key=True))
    pt = pt.model_copy(deep=True)
    box = pt.scenes["s1"].objects["box"]
    box.contents.clear()
    box.looted = True
    assert gm_fail_status(pt, ctx, "q.key") == {"allowed": False, "reason": "quest_required_for_ending"}


def test_f17_a_key_already_held_allows_the_failure():
    pt, ctx = game(world())
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("key.gold")
    assert gm_fail_status(pt, ctx, "q.key") == {"allowed": True, "reason": None}


def test_f17_an_independent_ending_allows_the_failure():
    pt, ctx = game(world(neutral_exit=True))
    assert gm_fail_status(pt, ctx, "q.key") == {"allowed": True, "reason": None}


def test_f17_a_second_giver_allows_the_failure_and_a_failed_giver_does_not():
    alt = quest("q.alt", "flag", flag="lever", activation="initial", rewards=REWARD)
    pt, ctx = game(world(quests=[alt]))
    assert gm_fail_status(pt, ctx, "q.key")["allowed"] is True
    pt = pt.model_copy(deep=True)
    pt.quests["q.alt"]["status"] = "failed"
    assert gm_fail_status(pt, ctx, "q.key") == {"allowed": False, "reason": "quest_required_for_ending"}


def test_f17_indirect_a_quest_that_collects_the_reward_key():
    door = quest("q.door", "collect", target="key.gold", activation="initial", optional=False)
    v = world(by_quest=False, by_key=False, quests=[door],
              extra_tr=[_t("t_c", "win_a", "out", {"quest_done": "q.door"})])
    pt, ctx = game(v)
    assert gm_fail_status(pt, ctx, "q.key") == {"allowed": False, "reason": "quest_required_for_ending"}


def test_f17_cyclic_dependency_terminates_and_counts_an_outside_source():
    # the exit needs flag 'seal'; q.b (collect the key) sets it; q.c (needs 'seal') gives the key back — a cycle.
    # Without another key source, failing q.key leaves it dead; with the chest key the chain stays possible.
    qb = quest("q.b", "collect", target="key.gold", activation="initial",
               rewards=[{"op": "set_flag", "flag": "seal", "value": True}])
    qc = quest("q.c", "flag", flag="seal", activation="initial", rewards=[{"op": "give_item", "item": "key.gold"}])
    for chest, allowed in ((False, False), (True, True)):
        v = world(by_quest=False, by_key=False, quests=[qb, qc], chest_key=chest,
                  extra_tr=[_t("t_c", "win_a", "out", {"flag": "seal"})])
        pt, ctx = game(v)
        assert gm_fail_status(pt, ctx, "q.key")["allowed"] is allowed, chest


@pytest.mark.parametrize("cid,qid", [("witches", "wt.q.oath"), ("shadow_kingdom", "sk.q.shadow_throne")])
def test_f17_shipped_campaigns_keep_their_protection(cid, qid):
    version = publish_builtin(load_builtin(cid))
    pt, ctx, _ = start(version, [template_hero("ann", "hero_template.warrior.veteran")], mode="gm")
    assert gm_fail_status(pt, ctx, qid)["allowed"] is False


# ====================================================================== F18: the validator and the reward key


def _codes(v, level="error"):
    return {i.code for i in validate_campaign(v.campaign, v.maps, build_catalog(v)) if i.level == level}


def test_f18_the_only_exit_by_the_reward_key_passes_publication():
    errs = _codes(world(by_quest=False))
    assert "no_terminal_reachable" not in errs and "transition_never_usable" not in errs, errs


def test_f18_and_the_engine_wins_by_it():
    pt, ctx = game(world(by_quest=False))
    assert pull_and_leave(pt, ctx, "t_b", "out2").outcome == "victory"


def test_f18_a_reward_that_never_comes_is_not_received():
    errs = _codes(world(by_quest=False, reward=[]))
    assert "no_terminal_reachable" in errs, errs


def test_f18_a_quest_that_can_never_be_done_gives_no_reward():
    errs = _codes(world(by_quest=False, objective={"otype": "flag", "flag": "nobody_sets_this"}))
    assert "no_terminal_reachable" in errs, errs


def test_f18_the_f17_world_still_publishes():
    assert "no_terminal_reachable" not in _codes(world())


@pytest.mark.parametrize("cid", ["witches", "shadow_kingdom"])
def test_f18_shipped_campaigns_still_validate_without_errors(cid):
    issues = validate_builtin(load_builtin(cid))
    assert not [i for i in issues if i.level == "error"], [i.code for i in issues if i.level == "error"]
