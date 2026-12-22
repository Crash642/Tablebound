"""0.3.3: dead ends of a story and of a conversation, found by the random walks of the night research (each test fails on
0.3.2). The real engine, ordinary commands of the players.

- a story fight after a won one: the limit of story enemies is about room, the fallen take none;
- one risky answer a turn: the second is shown closed, with the reason, instead of being refused after the tap;
- a hero who fell by the consequences of an answer is asked nothing more, and a finished game holds no open talk;
- the last narration does not wait for a phone that has left.
"""

from __future__ import annotations

import functools

from app.game import builtin_campaigns as bc
from app.game.views import hero_view

from .campaign_driver import Driver, template_hero
from .world_factory import hero, make_world, must, npc, refuse, scene, start

CELL = {"street_to_garden": (1, 2), "garden_to_study": (14, 9), "study_to_passages": (1, 7), "passages_to_ambush": (18, 1),
        "ambush_to_hall": (10, 1), "hall_to_accursed": (1, 1), "accursed_to_council": (1, 5)}


@functools.lru_cache(maxsize=None)
def version(cid: str):
    return bc.publish_builtin(bc.load_builtin(cid))


def talk(d: Driver, hero: str, npc: str, answers: list[str]) -> list:
    """The outcomes of the answers; the conversation is left at the end."""
    d.goto(hero, d.pt.characters[npc].pos.cell(), near=True)
    d.act(hero, {"type": "dialogue_start", "hero": hero, "npc": npc})
    out = []
    for a in answers:
        s = d.dialogue()
        assert s is not None, a
        out.append(d.try_({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": a}))
        d.settle()
    if (s := d.dialogue()) is not None:
        d.do({"type": "dialogue_leave", "session": s["id"]})
    return out


def shown(d: Driver) -> dict[str, dict]:
    return {o["id"]: o for o in d.dialogue()["render"]["options"]}


def to_the_council(seed: int) -> Driver:
    """Two players without a GM walk the whole Shadow Kingdom; the king doubts them, so two guards of the council
    attack first and are beaten."""
    d = Driver(version("shadow_kingdom"), [template_hero("h1", "hero_template.warrior.veteran"),
                                           template_hero("h2", "hero_template.guardian.bulwark")],
               mode="no_gm", seed=seed, death_mode="lenient")
    talk(d, "h1", "street.brule", ["invite"])
    d.travel("h1", "street_to_garden", CELL["street_to_garden"])
    talk(d, "h1", "garden.kanu", ["take_armlet"])
    d.travel("h1", "garden_to_study", CELL["garden_to_study"])
    for h, action in (("h1", "pull"), ("h1", "force"), ("h2", "pull"), ("h2", "force")):
        if not d.pt.flags.get("sk_panel_open"):
            d.interact(h, "panel", action)
    d.travel("h1", "study_to_passages", CELL["study_to_passages"])
    for h in d.living():
        for action in ("force", "use"):
            if d.obj("patrol").state == "guarded" and not d.obj("patrol").removed:
                try:
                    d.interact(h, "patrol", action)
                except AssertionError:
                    pass
    d.fight()
    d.interact(d.living()[0], "spyhole", "read")
    d.travel(d.living()[0], "passages_to_ambush", CELL["passages_to_ambush"])
    d.fight()
    d.travel(d.living()[0], "ambush_to_hall", CELL["ambush_to_hall"])
    talk(d, d.living()[0], "hall.kull", ["persuade", "insist"])
    assert d.pt.flags.get("sk_king_doubts"), "this seed convinces the king"
    d.travel(d.living()[0], "hall_to_accursed", CELL["hall_to_accursed"])
    d.fight()
    d.travel(d.living()[0], "accursed_to_council", CELL["accursed_to_council"])
    d.fight()
    return d


def test_the_finale_fight_of_the_shadow_kingdom_comes_after_the_guards_were_beaten():
    """«Взять их!» told of a fight that never came: the two fallen guards had used up the scene's limit of story enemies
    (2), so the false king was refused with a line only a GM could read."""
    d = to_the_council(seed=1)
    assert d.pt.scene == "council" and not d.pt.combat and len(d.living()) == 2
    talk(d, d.living()[0], "council.double", ["steel"])
    refused = [e.data for e in d.logs if e.kind == "world_refused"]
    assert not refused, refused
    assert d.pt.quests["sk.q.double_fight"]["status"] == "active"
    assert any(c.alive and c.side == "enemy" and c.pos.scene == "council" for c in d.pt.characters.values())
    d.fight()
    if not d.over:                                     # and the story can be finished by steel
        assert d.pt.flags.get("sk_throne_saved"), d.pt.flags


def test_a_second_risky_answer_is_not_offered_after_the_turn_was_spent():
    """The conversation showed the answer as open and the server refused it: «not your turn»."""
    for seed in range(1, 30):
        d = Driver(version("shadow_kingdom"), [template_hero("h1", "hero_template.warrior.veteran")], seed=seed)
        talk(d, "h1", "street.brule", ["invite"])
        d.travel("h1", "street_to_garden", CELL["street_to_garden"])
        d.goto("h1", d.pt.characters["garden.kanu"].pos.cell(), near=True)
        d.act("h1", {"type": "dialogue_start", "hero": "h1", "npc": "garden.kanu"})
        for a in ("doubt", "back"):
            s = d.dialogue()
            if s is None or a not in shown(d) or not d.try_({"type": "dialogue_choose", "session": s["id"], "step": s["step"],
                                                             "option": a}).ok:
                break
        else:
            s = d.dialogue()
            if s is not None and "doubt" in shown(d) and not shown(d)["doubt"]["tried"]:
                break
    else:
        raise AssertionError("no seed reaches the second risky answer")
    offered = shown(d)["doubt"]
    out = d.try_({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "doubt"})
    assert offered["available"] == out.ok, (offered, out.rejection)
    assert offered["reason"] == {"code": "turn_spent"}


BIRCH = {"id": "dlg.birch", "kind": "dialogue", "name": "Birch", "universal": False, "start": "s", "nodes": [
    {"id": "s", "speaker": "Birch", "text": "The branch is low.", "options": [
        {"id": "under", "text": "Go under it", "ops": [{"op": "damage", "amount": 50, "target": "self"}], "next": "fell"},
        {"id": "leave", "text": "Leave"}]},
    {"id": "fell", "speaker": "Birch", "text": "It strikes.", "options": [
        {"id": "on", "text": "Go on", "ops": [{"op": "set_flag", "flag": "on"}]}, {"id": "bye", "text": "Leave"}]}]}


def under_the_birch(*heroes: str):
    """The speaking hero falls by the consequences of their own answer, in the middle of the conversation."""
    v = make_world([scene(placements=[{"id": "b", "ref": "npc.birch", "cell": {"x": 2, "y": 2}}])],
                   extra_defs=[BIRCH, npc("npc.birch", ["dlg.birch"])])
    pt, ctx, _ = start(v, [hero(h) for h in heroes])
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.b"})
    s = pt.world["dialogue"]["active"]
    pt, _ = must(pt, ctx, {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "under"})
    assert not pt.characters["ann"].alive
    return pt, ctx


def test_a_hero_fallen_by_an_answer_is_not_asked_to_answer_on():
    pt, ctx = under_the_birch("ann", "bob")
    s = pt.world["dialogue"]["active"]
    shown_now = {o["id"]: o for o in hero_view(pt, ctx, "ann")["world"]["dialogue"]["options"]}
    assert not any(o["available"] for o in shown_now.values()) and shown_now["on"]["reason"] == {"code": "fallen"}
    refuse(pt, ctx, {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "on"})
    pt, _ = must(pt, ctx, {"type": "dialogue_leave", "session": s["id"]})
    assert pt.turn.active == "bob" and pt.world["dialogue"]["active"] is None


def test_a_conversation_does_not_outlive_the_game():
    pt, ctx = under_the_birch("ann")
    assert pt.outcome == "defeat" and pt.world["dialogue"]["active"] is None


def test_the_last_narration_is_closed_for_an_absent_player():
    """The host's «do not wait» worked in the middle of the game and was refused in the finale (game_over), so the last
    text waited for a phone that had already left."""
    d = Driver(version("key_and_door"), [template_hero("h1", "hero_template.warrior.veteran"),
                                         template_hero("h2", "hero_template.guardian.bulwark")], mode="no_gm", seed=1)
    assert d.interact("h1", "key", "take") and d.interact("h1", "pantry_door", "unlock")
    d.travel("h1", "back_door", (14, 7))
    d.travel("h1", "wicket", (8, 4))
    assert d.pt.outcome == "victory" and d.pt.pause.kind == "narrative"
    d.do({"type": "ack", "hero": "h1", "accept": True})
    assert d.pt.pause.awaiting == ["h2"]
    out = d.try_({"type": "narrative_skip_wait"})
    assert out.ok, out.rejection
    assert d.pt.pause is None
