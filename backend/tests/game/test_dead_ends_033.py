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
from app.game.engine import Actor
from app.game.views import hero_view, public_view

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
    """The survivor goes on at once, without a touch on the fallen player's phone, and the last words stay readable."""
    pt, ctx = under_the_birch("ann", "bob")
    assert pt.world["dialogue"]["active"] is None and pt.turn.active == "bob" and pt.outcome is None
    for v in (hero_view(pt, ctx, "ann"), hero_view(pt, ctx, "bob"), public_view(pt, ctx)):
        assert v["world"]["dialogue"] is None and "dialogue_busy" not in v["world"]
        assert [e["data"]["text"] for e in v["chronicle"] if e["kind"] == "narrate"] == ["It strikes."]
    refuse(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 1, "option": "on"}, "stale_choice")
    refuse(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "under"}, "stale_choice")
    must(pt, ctx, {"type": "end_turn", "hero": "bob"}, actor=Actor.player("bob"))


def birch_world(**kw):
    return make_world([scene(placements=[{"id": "b", "ref": "npc.birch", "cell": {"x": 2, "y": 2}}], **kw)],
                      extra_defs=[BIRCH, npc("npc.birch", ["dlg.birch"]), STORM])


STORM = {"id": "ev.storm", "kind": "event", "name": "Storm", "category": "negative", "impact": 1.0, "scope": "any",
         "ops": [{"op": "damage", "amount": 50, "target": "self"}], "repeatable": True, "contexts": []}


def test_the_last_words_of_a_private_talk_stay_with_its_owner():
    v = birch_world()
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")])
    ann = Actor.player("ann")
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.b", "private": True}, actor=ann)
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "under"}, actor=ann)
    assert pt.world["dialogue"]["active"] is None and pt.turn.active == "bob"
    assert [e.audience for e in out.logs if e.kind == "narrate"] == ["hero:ann"]
    for v in (hero_view(pt, ctx, "bob"), public_view(pt, ctx)):
        assert "It strikes." not in str(v) and "birch" not in str(v["chronicle"]).lower()
        assert v["world"]["dialogue"] is None and "dialogue_busy" not in v["world"]
    assert "It strikes." in str(hero_view(pt, ctx, "ann")["chronicle"])


def test_a_hero_struck_in_the_middle_of_an_open_talk_does_not_hold_the_others():
    """What an answer set off (a trigger of the scene) strikes after the next line has opened."""
    v = birch_world(triggers=[{"id": "t", "source": "flag", "condition": {"flag": "on"},
                               "ops": [{"op": "damage", "amount": 50, "target": "self"}]}])
    v = v.model_copy(update={"defs": v.defs | {"dlg.birch": BIRCH | {"nodes": [
        {"id": "s", "speaker": "Birch", "text": "Pull?", "options": [
            {"id": "pull", "text": "Pull", "ops": [{"op": "set_flag", "flag": "on"}], "next": "fell"}, {"id": "leave", "text": "Leave"}]},
        {"id": "fell", "speaker": "Birch", "text": "Something rumbles.", "options": [{"id": "bye", "text": "Leave"}]}]}}})
    pt, ctx, _ = start(type(v).model_validate(v.model_dump()), [hero("ann"), hero("bob")])
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.b"})
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "pull"})
    fallen = [h for h in ("ann", "bob") if not pt.characters[h].alive]
    assert fallen == ["ann"]
    assert pt.world["dialogue"]["active"] is None and pt.turn.active == "bob"
    assert [e.data["text"] for e in out.logs if e.kind == "narrate"] == ["Something rumbles."]


def test_the_choice_of_a_living_speaker_stays_open_when_a_companion_falls():
    v = birch_world()
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")])
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.b"})
    from app.game.effects import kill
    from app.game.engine import Tx, _finish
    tx = Tx(pt.model_copy(deep=True), ctx)
    kill(tx, tx.pt.characters["bob"], None)
    _finish(tx)
    s = tx.pt.world["dialogue"]["active"]
    assert s is not None and tx.pt.turn.active == "ann"
    pt, _ = must(tx.pt, ctx, {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "leave"})
    assert pt.world["dialogue"]["active"] is None and pt.turn.active == "ann"


def test_an_event_the_game_master_lets_happen_ends_the_talk_of_the_fallen():
    v = birch_world(event_pool={"id": "p", "events": ["ev.storm"], "frequency": "round"})
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="gm")
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.b"})
    pt, out = must(pt, ctx, {"type": "gm_trigger_event", "event": "ev.storm"}, actor=Actor("gm"))
    assert [h for h in ("ann", "bob") if not pt.characters[h].alive] == ["ann"]
    assert pt.world["dialogue"]["active"] is None and pt.turn.active == "bob"
    assert not [e for e in out.logs if e.kind == "narrate"]        # that line had been on the screen: not said again


def test_a_narration_does_not_wait_for_the_one_it_was_told_about():
    """The narration opens (every living hero is awaited) and only then its listener is struck down."""
    v = birch_world(narrative=[{"id": "n", "text_id": "tale", "area": [{"x": 2, "y": 3, "w": 1, "h": 1}]}])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")])
    from app.game.effects import kill
    from app.game.engine import Tx
    from app.game.narrative import _activate
    tx = Tx(pt.model_copy(deep=True), ctx)
    _activate(tx, "s1:n")
    assert tx.pt.pause.awaiting == ["ann", "bob"]
    kill(tx, tx.pt.characters["ann"], None)
    assert tx.pt.pause.awaiting == ["bob"]
    kill(tx, tx.pt.characters["bob"], None)
    assert tx.pt.pause.awaiting == ["bob"]             # the last text of a lost game is still read and closed


def talk_of(nodes, answers):
    """One hero answers a keeper; the texts of the lines that followed and whether the talk is still open."""
    d = {"id": "dlg.e", "kind": "dialogue", "name": "E", "universal": False, "start": "a", "nodes": nodes}
    v = make_world([scene(placements=[{"id": "e", "ref": "npc.e", "cell": {"x": 2, "y": 2}}])],
                   extra_defs=[d, npc("npc.e", ["dlg.e"])])
    pt, ctx, _ = start(v, mode="solo")
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.e"})
    seen = []
    for a in answers:
        s = pt.world["dialogue"]["active"]
        pt, _ = must(pt, ctx, {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": a})
        s = pt.world["dialogue"]["active"]
        seen.append(s and s["node"])
    return seen, pt


def line(id_, *options):
    return {"id": id_, "speaker": "E", "text": id_, "options": list(options)}


ASK = {"id": "ask", "text": "Ask", "next": "b"}
GIFT = {"id": "gift", "text": "Take", "ops": [{"op": "give_item", "item": "pot.heal"}]}


def test_a_talk_ends_when_the_way_on_only_goes_round_what_was_taken():
    """A12: «ask» → «take the gift» → the first line again, with nothing but «ask» left, for ever."""
    seen, pt = talk_of([line("a", ASK, {"id": "bye", "text": "Leave"}), line("b", GIFT)], ["ask", "gift"])
    assert seen == ["b", None] and pt.characters["ann"].inventory.count("pot.heal") == 1


def test_turning_the_page_of_a_talk_is_not_recorded_as_a_decision():
    """The recap after a break said «last decision: Go on»."""
    _, pt = talk_of([line("a", ASK, {"id": "bye", "text": "Leave"}), line("b", {"id": "on", "text": "Go on", "next": "c"}), line("c", GIFT)], ["ask", "on", "gift"])
    assert [(e["data"]["text"], bool(e["data"].get("exit"))) for e in pt.chronicle if e["kind"] == "dialogue_choice"] == [("Ask", False), ("Go on", True), ("Take", False)]


def test_a_talk_stays_open_while_a_line_was_not_heard():
    news = {"id": "news", "text": "Any news?", "next": "c"}
    seen, _ = talk_of([line("a", ASK, news, {"id": "bye", "text": "Leave"}), line("b", GIFT), line("c", {"id": "back", "text": "Back", "next": "a"})],
                      ["ask", "gift", "news", "back"])
    assert seen == ["b", "a", "c", "a"]


def test_the_last_line_without_answers_stays_on_screen_until_it_is_left():
    seen, pt = talk_of([line("a", ASK), line("b")], ["ask"])
    s = pt.world["dialogue"]["active"]
    assert seen == ["b"] and s["render"]["text"] == "b" and s["render"]["options"] == []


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
