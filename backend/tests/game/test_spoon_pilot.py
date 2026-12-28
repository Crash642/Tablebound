"""The pilot scenes of the Seventh Spoon: figures change with their own line, the evening is a decision of its own, the fork
opens step by step and decides nothing for the walker, the wood keeps its secrets, the white deer comes once or never."""
from __future__ import annotations

import json

import pytest

from app.game import events, stage
from app.game.views import hero_view, public_view
from game.spoon_party import Dice, Party

BEEN = ("met", "breadout", "evening", "wedding")


def look(g, hero=None):
    v = hero_view(g.pt, g.ctx, hero, []) if hero else public_view(g.pt, g.ctx, [])
    return v if isinstance(v, dict) else v.model_dump(mode="json")


def people(g):
    return {n["id"].split(".", 1)[1]: n for n in look(g)["npcs"]}


def dogs(g):
    return {k for k in people(g) if k.startswith("ser")}


def fed_icon(g):
    return look(g)["names"]["sp.npc.c1.fed"]["icon"]


def page(g):
    """Turn one page of a line that has nothing to answer."""
    (only,) = [o for o in g.choices() if o.startswith("n_")]
    g.select(only)


# ------------------------------------------------------------------ P1 the wedding

def test_the_figures_change_with_the_line_that_tells_it():
    g = Party(2)
    g.open("a", "fed", read=False)
    barrel = fed_icon(g)
    g.select("knock")
    assert g.node() == "knock_0" and fed_icon(g) == barrel and not dogs(g) and not g.pt.flags.get("met")
    page(g)
    assert g.node() == "knock_1" and fed_icon(g) != barrel and not dogs(g)
    page(g)
    assert g.node() == "knock_2" and not dogs(g)
    page(g)
    assert g.node() == "knock_3" and dogs(g) == {"ser1"}
    g.reload()
    assert dogs(g) == {"ser1"} and fed_icon(g) != barrel
    g.forward()
    assert g.node() == "many"


@pytest.mark.parametrize("pages", range(6))
def test_a_talk_broken_at_any_line_leaves_one_dog_and_one_loaf(pages):
    g = Party(1)
    g.open("a", "fed", read=False)
    g.select("knock")
    for _ in range(pages):
        page(g)
    g.leave()
    for _ in range(4):                                  # the dog comes by itself, and there is never a second one
        g.do({"type": "end_turn", "hero": "a"})
        g.settle()
        assert len(dogs(g)) == (1 if pages else 0)
    g.open("a", "fed")
    if not pages:                                       # he never jumped down: the barrel is knocked on again
        g.select("knock")
        g.forward()
    assert g.node() == "many" and "knock" not in g.choices() and len(dogs(g)) == 1
    g.select("bread")
    g.forward()
    g.leave()
    assert sum(e.kind == "item_gained" and e.data["item"] == "sp.item.bread" for e in g.logs) == 1
    assert g.pt.flags["breadout"] and not g.pt.flags.get("evening") and g.pt.pause is None and g.dialogue() is None
    g.do({"type": "end_turn", "hero": "a"})             # the day is the player's again
    g.settle()
    assert g.pt.turn.active == "a" and not g.pt.turn.acted


def test_the_evening_begins_by_its_own_decision_and_survives_a_load():
    g = Party(2)
    day = {"yav", "hor", "ost"}
    g.jump("fair", "met", "downbarrel", "breadout", "dayep")
    g.do({"type": "end_turn", "hero": g.pt.turn.active})
    g.settle()
    assert g.pt.flags["fedcalls"] and "fed2" in g.here() and day <= g.here()
    g.open("a", "fed2")
    g.leave()                                           # not yet: he waits, the day goes on
    assert not g.pt.flags.get("evening") and day <= g.here()
    g.open("a", "fed2")
    g.select("evening")
    assert g.node() == "evening_0" and not g.pt.flags.get("evening") and "yav" in g.here()
    g.leave()                                           # broken off before the lamps were lit: the choice is still there
    g.open("a", "fed2")
    g.select("evening")
    page(g)
    assert g.node() == "evening_1" and g.pt.flags["evening"] and "yav" not in g.here()
    evening = {"dance", "swa", "mate", "gil"}
    assert evening <= g.here()
    g.leave()
    g.reload()
    assert g.pt.flags["evening"] and evening <= g.here() and "yav" not in g.here()
    g.open("a", "fed2")
    assert "evening" not in g.choices()


# ------------------------------------------------------------------ P2 the fork

def wood(size=2, *flags, dice=None, **kw):
    g = Party(size, dice=dice, **kw)
    g.jump("wood", *BEEN, *flags)
    g.open("a", "grove")
    g.select("rid")
    g.forward()
    g.select("a4")
    g.forward()
    g.leave()
    return g


def at_fork(g, hero="a"):
    g.open(hero, "gap0")
    return g.choices()


def test_the_last_test_opens_after_the_questions_and_a_risk_is_always_allowed():
    g = wood(2, "boot")
    g.goto("a", (11, 8))
    g.settle()
    assert g.pt.flags["voices"] and not g.pt.flags.get("forked") and g.dialogue() is None       # walking there decides nothing
    first = at_fork(g)
    assert {"q_what", "q1", "pick"} <= first and not {"q_leg", "q3", "q5"} & first              # what Ostap said at the wedding helps
    g.select("q_what")
    g.forward()
    assert "q_leg" in g.choices() and "q3" not in g.choices()
    g.leave()
    g.reload()
    assert {"q_leg", "pick"} <= at_fork(g, "b") and "q3" not in g.choices()                     # another hero goes on from there
    g.select("q_leg")
    g.forward()
    assert "q3" in g.choices() and "q5" not in g.choices()
    g.select("q3")
    g.forward()
    assert "q5" in g.choices() and "q3" not in g.choices()
    g.select("q5")
    g.forward()
    assert "pick" in g.choices()


@pytest.mark.parametrize("side,back,flag", [("toright", "backr", "right"), ("toleft", "backl", "left")])
def test_a_side_is_taken_only_after_it_is_confirmed(side, back, flag):
    g = wood()
    at_fork(g)
    assert "q1" not in g.choices()                      # nobody helped Ostap with his boot: that question is not known
    g.select("pick")
    g.select(side)
    g.select(back)
    g.select("think")
    assert not g.pt.flags.get("forked") and "gap0" in g.here()
    g.leave()
    at_fork(g, "b")                                     # the second hero comes up and risks it without any evidence
    g.select("pick")
    g.select(side)
    g.select(flag)
    assert g.pt.flags["forked"] and g.pt.flags[flag] and "gap0" not in g.here()
    assert not g.pt.flags.get({"right": "left", "left": "right"}[flag])
    assert bool(g.pt.combat) == (flag == "left") and ("root" in g.here()) == (flag == "right")


# ------------------------------------------------------------------ P3 the wood keeps its secrets

def test_the_owl_glade_shows_its_six_surfaces_and_no_pit_is_seen_beforehand():
    g = wood(1)
    g.goto("a", (22, 11), near=True)
    g.goto("a", (23, 9), near=True)
    kinds = {o["id"]: o["ref"] for o in look(g)["objects"] if o["id"].startswith("glade")}
    assert kinds == {"glade0": "sp.obj.moss", "glade1": "sp.obj.moss", "glade2": "sp.obj.twigs", "glade3": "sp.obj.twigs",
                     "glade4": "sp.obj.stone", "glade5": "sp.obj.stone"}
    pits = {i: o for i, o in g.pt.scenes["wood"].objects.items() if i.startswith("pit")}
    fallen = {i for i, o in pits.items() if o.state == "triggered"}      # the way to the glade may run over one
    assert len(pits) == 5 and len(fallen) <= 1
    g.jump("wood")                                      # the whole wood is open to the eyes, and still nothing is given away
    g.pt.scenes["wood"].explored = ["1" * 28] * 20
    for v in (look(g), look(g, "a")):
        assert {o["id"] for o in v["objects"] if "pit" in o["id"] or "pit" in o["ref"]} == fallen
        assert not (set(pits) - fallen) & set(json.dumps(v).replace('"', " ").split())


def test_nothing_sent_to_the_screens_tells_the_false_voice_from_the_true_one():
    g = wood(2, "boot", "maratip")
    at_fork(g)
    seen = []
    for o in ("q_what", "q_leg", "q1", "q4", "q3", "q5"):
        g.select(o, read=False)
        while True:
            for v in (look(g), look(g, "a"), look(g, "b")):
                seen.append(json.dumps(v, ensure_ascii=False).lower())
            if g.choices() and next(iter(g.choices())).startswith("n_") and len(g.choices()) == 1:
                page(g)
            else:
                break
    assert all(w not in s for s in seen for w in ("mara", "мара", "sp.enemy", "sp.enc", "go_mara", "чужой голос"))
    v = look(g)
    sides = {n["id"]: (n["ref"], n["name"], v["names"][n["ref"]]["icon"]) for n in v["npcs"] if n["id"] in ("wood.gap0", "wood.gap1")}
    assert sides["wood.gap0"] == sides["wood.gap1"]     # one figure, one picture for both sides


def test_only_the_gifted_player_understands_the_frog():
    g = wood(2)
    g.open("a", "net")
    g.select("free")
    page(g)
    assert g.node() == "free_1" and g.owns("a", "sp.item.gift")
    mine, other, table = look(g, "a"), look(g, "b"), look(g)
    assert "лапы мёрзнут" in mine["world"]["dialogue"]["aside"]
    for v in (other, table):
        assert "aside" not in v["world"]["dialogue"] and "мёрзнут" not in json.dumps(v, ensure_ascii=False)
        assert "кваканье" in v["world"]["dialogue"]["text"]
    solo = wood(1)
    solo.open("a", "net")
    solo.select("free")
    page(solo)
    assert "лапы мёрзнут" in look(solo)["world"]["dialogue"]["aside"]      # one player, one screen


def test_the_private_line_is_never_given_a_voice():
    v = json.loads(Party(1).ctx.version.model_dump_json())
    x = next(x for x in stage.lines(v).values() if x.ref == "a:sp.dlg.w.net#free_1")
    p = stage.Pack("witches_spoon")
    p.voice = {x.ref: stage.Voice(audio="sp.v.any", sha=stage.sha(x.text))}
    assert stage.voice_of(p, x, None) == (None, "text_only")


# ------------------------------------------------------------------ P4 the white deer

class Woods(Dice):
    """Every roll high; the draws of the rare meeting come from ``deer`` (True: it comes)."""

    def __init__(self, deer=()):
        super().__init__()
        self.deer, self.asked = list(deer), 0

    def draw(self, seed, cursor, lo, hi):
        if hi == events.STAGE1_SCALE:
            self.asked += 1
            return lo if self.deer and self.deer.pop(0) else hi
        return super().draw(seed, cursor, lo, hi)


def rounds(g, n):
    for _ in range(n * len(g.pt.heroes)):
        g.do({"type": "end_turn", "hero": g.pt.turn.active})
        g.settle()


def deers(g):
    return [e for e in g.logged("event") if e.data["event"] == "sp.event.deer"]


def test_two_misses_then_the_deer_then_never_again_even_after_a_load():
    d = Woods()
    g = Party(2, dice=d)
    rounds(g, 3)
    assert d.asked == 0                                 # the wedding spends nothing
    g.jump("wood", *BEEN)
    d.deer = [False, False, True]
    rounds(g, 2)
    assert d.asked == 2 and not deers(g)                # two misses are not a meeting
    g.reload()
    rounds(g, 1)
    assert d.asked == 3 and len(deers(g)) == 1 and any("белый олень" in t for t in g.told())
    for h in g.pt.heroes:
        assert "effect.fortune.weak" in g.hero(h).temp_buff.model_dump_json()
    d.deer = [True] * 20
    rounds(g, 4)
    g.reload()
    rounds(g, 4)
    assert len(deers(g)) == 1 and d.asked == 3          # once a game, and no more draws
    assert all(g.hero(h).temp_buff is None for h in g.pt.heroes)                  # three turns of luck have passed


def test_a_passage_may_end_without_the_deer_and_nothing_is_spent_elsewhere():
    d = Woods([False] * 100)
    g = Party(1, dice=d)
    g.jump("wood", *BEEN)
    rounds(g, 5)
    asked = d.asked
    assert asked == 5 and not deers(g)
    g.jump("slope")
    rounds(g, 5)
    assert d.asked == asked and not deers(g)


def test_the_deer_may_come_in_the_first_round_before_a_word_with_the_old_man_of_the_wood():
    """Nothing has to be heard or opened first. And whoever connects again sees the same showing, not another one."""
    d = Woods()
    g = Party(2, dice=d)
    g.jump("wood", *BEEN)
    quests = [(q["id"], q["status"]) for q in look(g)["quests"]]
    d.deer = [True]
    g.do({"type": "end_turn", "hero": g.pt.turn.active})
    before = len(g.logs)
    g.do({"type": "end_turn", "hero": g.pt.turn.active})
    assert g.pt.turn.round == 2 and d.asked == 1 and len(deers(g)) == 1
    assert ("sp.q.wood", "active") in quests and [(q["id"], q["status"]) for q in look(g)["quests"]] == quests
    assert not g.logged("dialogue_started")
    version = g.ctx.version.model_dump(mode="json")

    def table():
        return stage.dress(look(g), g.pt.model_dump(mode="json"), version, "public")["pause"]

    first = table()
    assert "белый олень" in first["text"] and first["play"]
    g.reload()
    assert (table()["key"], table()["play"]) == (first["key"], first["play"])
    fresh = [e for e in g.logs[before:] if e.kind == "event"]
    g.settle()
    assert len(fresh) == 1 and len(deers(g)) == 1 and look(g)["pause"] is None


@pytest.mark.parametrize("scene", ["fair", "house", "below", "slope", "hill", "court", "mill"])
def test_the_rare_meeting_belongs_to_the_wood(scene):
    d = Woods()
    g = Party(1, dice=d)
    if scene != g.pt.scene:
        g.jump(scene, *BEEN)
    if g.dialogue() is not None:                        # the watch of the hill lets them by
        g.select("bluff4")
        g.forward()
    d.deer, d.asked = [True] * 50, 0
    rounds(g, 2)
    assert g.pt.turn.round >= 3 and d.asked == 0 and not deers(g)
    assert [s.id for s in g.ctx.version.campaign.scenes if s.event_pool] == ["wood"]


@pytest.mark.parametrize("draw, comes", [(18_000, True), (18_001, False)])
def test_the_chance_of_the_meeting_is_eighteen_in_a_thousand_a_round(draw, comes):
    class One(Woods):
        def draw(self, seed, cursor, lo, hi):
            return draw if hi == events.STAGE1_SCALE else super().draw(seed, cursor, lo, hi)

    g = Party(1, dice=One())
    g.jump("wood", *BEEN)
    rounds(g, 1)
    assert bool(deers(g)) is comes


def test_no_deer_steps_into_a_fight():
    d = Woods()
    g = Party(2, dice=d)
    g.jump("wood", *BEEN)
    d.deer, d.asked = [True] * 50, 0
    from app.game.engine import Tx
    from app.game.events import _boundary
    g.pt.combat = True
    _boundary(Tx(g.pt, g.ctx), "round", "round:900", None)
    assert d.asked == 0
