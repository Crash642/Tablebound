"""0.3.3 W23, A09, A14 — what the check of a campaign says about ways that end.

W23: a required quest that can be failed for good was refused even when the author has an ending for those who failed.
A09: a key only one character can give counted as obtainable although the character leaves before anybody can talk to them.
A14: «visit it twice» passed as completable, while the engine counts one place once."""

from __future__ import annotations

import pytest

from app.game import issue_texts, publish, validate
from app.game.dice import ScriptedRng
from app.game.engine import build_catalog
from app.game.validate import validate_campaign

from .world_factory import gather, make_world, map_def, must, npc, quest, scene, start

ELDER = {"id": "elder", "ref": "npc.elder", "cell": {"x": 2, "y": 2}}
GUARD = {"id": "guard", "ref": "npc.guard", "cell": {"x": 2, "y": 2}}
KEY = {"op": "give_item", "item": "key.iron"}
BYE = {"id": "bye", "text": "Leave"}


def flag(name, value=True):
    return {"op": "set_flag", "flag": name, "value": value}


def risky(id_, *ops, fail=(), **kw):
    return {"id": id_, "text": id_, "check": {"stat": "strength", "difficulty": "normal"}, "ops": list(ops), "fail_ops": list(fail), **kw}


def person(name, *options):
    """An NPC with one line and these answers."""
    talk = {"id": f"dlg.{name}", "kind": "dialogue", "name": f"Talk of {name}", "universal": False, "start": "a",
            "nodes": [{"id": "a", "speaker": name, "text": "Well?", "options": [*options, BYE]}]}
    return [npc(f"npc.{name}", [talk["id"]]), talk]


def way(id_, a, b, *, two_way=False, **condition):
    return {"id": id_, "from_scene": a, "from_point": "out", "to_scene": b, "to_point": "in", "two_way": two_way, "condition": condition}


END = scene("end", role="terminal", outcome="victory")
LOST = scene("lost", role="terminal", outcome="defeat")


def world(scenes, ways, defs=(), quests=(), **kw):
    v = make_world(scenes, extra_defs=list(defs), quests=list(quests), transitions=ways, **kw)
    return v.model_copy(update={"campaign": v.campaign.model_copy(update={"start_point": "in"})})


def check(v, **kw):
    return validate_campaign(v.campaign, v.maps, build_catalog(v), **kw)


def found(issues, level="error"):
    return {(i.code, i.ref) for i in issues if i.level == level}


def codes(issues, level="error"):
    return {i.code for i in issues if i.level == level}


def ru(issues, code):
    return issue_texts.localize(next(i for i in issues if i.code == code).model_dump(), "ru")["text"]


# ------------------------------------------------------------------------------------------------ W23

TRUST = quest("q.trust", "flag", flag="won", activation="initial", optional=False)
WON = way("win", "s1", "end", quest_done="q.trust")


def trial(*more_ways, fail=(), s1=(), more=(), **s2):
    return world([scene("s1", placements=[ELDER]), END, *more], [WON, *more_ways],
                 [TRUST, *person("elder", risky("try", flag("won"), fail=fail))], [{"quest": "q.trust"}])


def test_a_required_quest_may_be_failed_when_an_ending_is_left():
    issues = check(trial(way("lose", "s1", "lost"), more=[LOST]))
    assert codes(issues) == set()
    assert ("quest_failure_has_ending", "q.trust") in found(issues, "warning")
    assert "Финал и тогда достижим" in ru(issues, "quest_failure_has_ending")


def test_the_same_quest_without_that_ending_is_still_refused_by_name():
    issues = check(trial())
    assert found(issues) >= {("quest_needs_check", "q.trust")} and "ending_needs_check" in codes(issues)
    message = next(i.message for i in issues if i.code == "quest_needs_check")
    assert "'q.trust'" in message and "add another way" in message
    text = ru(issues, "quest_needs_check")
    assert "q.trust" in text and "Дайте второй способ" in text          # the Workshop puts the card's name in place of the code


def test_an_ending_opened_by_the_failure_itself_is_a_way_on_in_the_check_and_in_the_game():
    v = trial(way("lose", "s1", "lost", flag="failed"), fail=[flag("failed")], more=[LOST])
    issues = check(v)
    assert codes(issues) == set() and "ending_never_reached" not in codes(issues, "warning")
    pt, ctx, _ = start(v, mode="solo", rng=ScriptedRng([1, 1, 1, 1]))
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.elder"})
    s = pt.world["dialogue"]["active"]
    pt, _ = must(pt, ctx, {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "try"})
    assert pt.flags.get("failed") and not pt.flags.get("won")
    if pt.turn.active != "ann" or pt.turn.acted:
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, _ = must(gather(pt, ctx, "lose"), ctx, {"type": "travel", "hero": "ann", "transition": "lose"})
    assert pt.outcome == "defeat"


def test_an_ending_opened_only_by_failure_does_not_save_a_story_without_the_other_one():
    """Failure leads out, success leads nowhere: the flag of the quest opens no passage."""
    v = world([scene("s1", placements=[ELDER]), LOST], [way("lose", "s1", "lost", flag="failed")],
              [TRUST, *person("elder", risky("try", flag("won"), fail=[flag("failed")]))], [{"quest": "q.trust"}])
    assert codes(check(v)) == {"quest_needs_check", "ending_needs_check"}


def test_a_party_that_went_too_far_before_the_check_is_still_stuck():
    """The ending for the others lies before a passage without a way back, the check behind it."""
    v = world([scene("s1"), scene("s2", placements=[ELDER]), END, LOST],
              [way("go", "s1", "s2"), way("lose", "s1", "lost"), way("win", "s2", "end", quest_done="q.trust")],
              [TRUST, *person("elder", risky("try", flag("won")))], [{"quest": "q.trust"}])
    issues = check(v)
    assert found(issues) == {("quest_needs_check", "q.trust")}
    assert "one-way transition go" in next(i.message for i in issues if i.code == "quest_needs_check")


def test_passing_one_check_and_failing_the_next_is_looked_at():
    """Every check failed -> the party stays by the other ending. The first one passed -> it is shut in with the second."""
    first = person("guard", risky("in", flag("inside")))
    v = world([scene("s1", placements=[GUARD]), scene("s2", placements=[ELDER]), END, LOST],
              [way("go", "s1", "s2", flag="inside"), way("lose", "s1", "lost"), way("win", "s2", "end", quest_done="q.trust")],
              [TRUST, *first, *person("elder", risky("try", flag("won")))], [{"quest": "q.trust"}])
    assert found(check(v)) == {("quest_needs_check", "q.trust")}
    v.campaign.transitions.append(v.campaign.transitions[1].model_copy(update={"id": "lose2", "from_scene": "s2"}))
    assert codes(check(v)) == set()


def test_only_the_quest_that_shuts_the_way_is_named():
    side = quest("q.side", "flag", flag="sung", activation="initial", optional=False)
    v = world([scene("s1"), scene("s2", placements=[ELDER]), END, LOST],
              [way("go", "s1", "s2"), way("lose", "s1", "lost"), way("win", "s2", "end", quest_done="q.trust")],
              [TRUST, side, *person("elder", risky("try", flag("won")), risky("sing", flag("sung")))],
              [{"quest": "q.trust"}, {"quest": "q.side"}])
    issues = check(v)
    assert found(issues) == {("quest_needs_check", "q.trust")}
    assert ("quest_failure_has_ending", "q.side") in found(issues, "warning")


def test_many_unrelated_checks_do_not_hide_a_dead_end():
    v = world([scene("s1"), scene("s2", placements=[ELDER]), END, LOST],
              [way("go", "s1", "s2"), way("lose", "s1", "lost"), way("win", "s2", "end", quest_done="q.trust"),
               *(way(f"x{i}", "s2", "s1", flag=f"g{i}", flag_absent="won") for i in range(16))],
              [TRUST, *person("elder", risky("try", flag("won")), *(risky(f"c{i}", flag(f"g{i}")) for i in range(16)))],
              [{"quest": "q.trust"}])
    assert found(check(v)) == {("quest_needs_check", "q.trust")}


@pytest.mark.parametrize("most,errors", [(1, set()), (2, {"soft_lock"})])
def test_one_hero_meets_one_end_of_a_check_and_two_heroes_may_meet_both(most, errors):
    """Failure shuts one ending, success the other one: a single hero always has a way, two heroes can shut both."""
    v = world([scene("s1", placements=[ELDER]), END, LOST],
              [way("win", "s1", "end", flag_absent="failed"), way("lose", "s1", "lost", flag_absent="won")],
              person("elder", risky("try", flag("won"), fail=[flag("failed")])), party={"max_heroes": most})
    assert codes(check(v)) & {"soft_lock", "ending_needs_check"} == errors


def test_a_search_that_stopped_is_told_from_a_dead_end(monkeypatch):
    v = trial(way("lose", "s1", "lost"), more=[LOST])
    monkeypatch.setattr(validate, "FAILURE_STATES", 1)
    issues = check(v)
    assert codes(issues) == set() and ("failure_not_checked", "q.trust") in found(issues, "warning")
    assert ru(issues, "failure_not_checked").startswith("Не удалось проверить полностью")
    whole = check(v, max_states=1)
    assert not codes(whole) & {"soft_lock", "quest_needs_check", "ending_needs_check", "no_terminal_reachable"}
    assert ru(whole, "analysis_limit").startswith("Не удалось проверить полностью")


# ------------------------------------------------------------------------------------------------ A09

def leaves(state="gone", source="scene_enter", **kw):
    return {"id": "leave", "source": source, "ops": [{"op": "npc_state", "npc": "elder", "state": state}], **kw}


def keeper(*triggers, things=(), **kw):
    return world([scene("s1", placements=[ELDER, *things], triggers=list(triggers)), END], [way("win", "s1", "end", has_item="key.iron")],
                 person("elder", {"id": "take", "text": "Take", "ops": [KEY]}), **kw)


@pytest.mark.parametrize("state", ["gone", "silent"])
def test_the_only_key_leaves_with_its_keeper(state):
    issues = check(keeper(leaves(state)))
    assert ("key_giver_gone", "win") in found(issues) and "no_terminal_reachable" in codes(issues)
    assert ("npc_gone_on_entry", "elder") in found(issues, "warning")
    assert "'npc.elder' leaves or falls silent" in next(i.message for i in issues if i.code == "npc_gone_on_entry")


def test_the_engine_agrees_that_nobody_can_talk_to_them():
    pt, ctx, _ = start(keeper(leaves()), mode="solo")
    assert pt.characters["s1.elder"].pos.scene == "@offstage"


LYING = {"id": "k", "ref": "key.iron", "cell": {"x": 4, "y": 2}}


@pytest.mark.parametrize("triggers,things", [
    ([], ()),
    ([leaves()], [LYING]),                                                              # another key within reach
    ([leaves(), {"id": "back", "source": "round", "ops": [{"op": "npc_state", "npc": "elder", "state": "active"}]}], ()),   # comes back later
    ([leaves(condition={"flag": "alarm"})], ()),                                        # leaves only if …
    ([leaves(source="round")], ()),                                                     # there is time to talk
    ([{"id": "back", "source": "scene_enter", "order": 1, "ops": [{"op": "npc_state", "npc": "elder", "state": "active"}]}, leaves()], ()),
])
def test_a_key_that_can_be_had_is_never_refused(triggers, things):
    assert codes(check(keeper(*triggers, things=things))) == set()


def test_a_keeper_sent_away_from_the_next_scene_can_be_asked_before():
    v = world([scene("s1", placements=[ELDER]), scene("s2", triggers=[leaves()]), END],
              [way("go", "s1", "s2", two_way=True), way("win", "s2", "end", has_item="key.iron")],
              person("elder", {"id": "take", "text": "Take", "ops": [KEY]}))
    assert codes(check(v)) == set()
    first = world([scene("s1", triggers=[leaves()]), scene("s2", placements=[ELDER]), END],         # …but not after the very first scene
                  [way("go", "s1", "s2", two_way=True), way("win", "s2", "end", has_item="key.iron")],
                  person("elder", {"id": "take", "text": "Take", "ops": [KEY]}))
    assert ("key_giver_gone", "win") in found(check(first))


# ------------------------------------------------------------------------------------------------ A14

def errand(otype, count, *, optional=False, things=(), regions=None, defs=(), quest_scene=None, **goal):
    q = quest("q.v", otype, count=count, optional=optional, activation="initial", **goal)
    return world([scene("s1", placements=list(things)), scene("s2"), END],
                 [way("go", "s1", "s2", two_way=True), way("win", "s1", "end", **({} if optional else {"quest_done": "q.v"}))],
                 [q, *defs], [{"quest": "q.v", **({"scene": quest_scene} if quest_scene else {})}],
                 maps=[map_def(regions=regions)] if regions else None)


def travel(pt, ctx, transition="go"):
    pt, _ = must(gather(pt, ctx, transition), ctx, {"type": "travel", "hero": "ann", "transition": transition})
    return must(pt, ctx, {"type": "end_turn", "hero": "ann"})[0]


def test_coming_back_is_not_a_second_visit():
    v = errand("visit", 2, area="s2")
    pt, ctx, _ = start(v, mode="solo")
    for _ in range(4):
        pt = travel(pt, ctx)
    assert pt.quests["q.v"]["progress"] == 1 and pt.quests["q.v"]["status"] == "active"
    issues = check(v)
    assert ("quest_count_too_high", "q.v") in found(issues)
    message = next(i.message for i in issues if i.code == "quest_count_too_high")
    assert "'q.v' asks for 2" in message and "1 at most" in message and "set the number to 1" in message
    assert "повторные посещения не считаются" in ru(issues, "quest_count_too_high")


ALTARS = [{"id": f"a{i}", "ref": "obj.altar", "cell": {"x": 2 + i, "y": 4}} for i in range(2)]
SHRINE = [{"id": "shrine", "purpose": "area", "rects": [{"x": 4, "y": 2, "w": 2, "h": 1}]}]
TWO_ANSWERS = person("elder", {"id": "one", "text": "1"}, {"id": "two", "text": "2"})


@pytest.mark.parametrize("fits,over,kw", [
    (1, 2, dict(otype="visit", quest_scene="s2")),                                       # the scene chosen in the campaign
    (2, 3, dict(otype="visit", area="shrine", regions=SHRINE)),                          # the same zone on two scenes: two places
    (2, 3, dict(otype="interact", target="obj.altar", things=ALTARS)),                   # different objects
    (3, 4, dict(otype="dialogue", target="dlg.elder", things=[ELDER], defs=TWO_ANSWERS)),  # different answers («Leave» is one)
    (1, 2, dict(otype="dialogue", target="dlg.elder", flag="one", things=[ELDER], defs=TWO_ANSWERS)),
])
def test_the_check_counts_what_the_engine_counts(fits, over, kw):
    assert codes(check(errand(count=fits, **kw))) == set()
    assert ("quest_count_too_high", "q.v") in found(check(errand(count=over, **kw)))


def test_two_zones_of_one_code_are_two_visits_in_the_game():
    pt, ctx, _ = start(errand("visit", 2, area="shrine", regions=SHRINE), mode="solo")
    for i in range(2):
        pt.characters["ann"].pos.x, pt.characters["ann"].pos.y = 3, 2
        pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 4, "y": 2})
        assert pt.quests["q.v"]["progress"] == i + 1
        pt = travel(must(pt, ctx, {"type": "end_turn", "hero": "ann"})[0], ctx)
    assert pt.quests["q.v"]["status"] == "done"


def test_an_optional_quest_with_such_a_number_is_only_a_warning():
    issues = check(errand("visit", 2, area="s2", optional=True))
    assert codes(issues) == set() and ("quest_count_too_high", "q.v") in found(issues, "warning")


def test_a_story_published_before_keeps_its_rules(monkeypatch):
    """The new remark is for drafts: a version published by an older check loads and plays exactly as it was."""
    v = errand("visit", 2, area="s2")
    cat = build_catalog(v)
    with pytest.raises(publish.PublishRefused):
        publish.publish_campaign(v.campaign, v.maps, cat)
    with monkeypatch.context() as m:
        m.setattr(publish, "validate_campaign", lambda *a, **k: [])
        old = publish.publish_campaign(v.campaign, v.maps, cat)
    again = type(old).model_validate_json(old.model_dump_json())
    assert publish.version_hash(again) == old.content_hash
    pt, ctx, _ = start(again, mode="solo")
    pt = travel(pt, ctx)
    assert pt.quests["q.v"] == {**pt.quests["q.v"], "progress": 1, "count": 2, "status": "active"}


@pytest.mark.parametrize("code", ["failure_not_checked", "quest_failure_has_ending", "quest_count_too_high", "key_giver_gone", "npc_gone_on_entry"])
def test_new_remarks_have_russian_and_blind_texts(code):
    assert code in issue_texts.RU and code in validate.BLIND_TEXT
