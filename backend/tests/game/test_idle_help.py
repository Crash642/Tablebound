"""B5.3 §1: a help that would change nothing is told beforehand and is not confirmed. One rule (``effects.idle``) stands behind
the button, the command that comes past the button and the choice that has grown old meanwhile."""
from __future__ import annotations

import pytest

from app.game import effects as fx
from app.game import engine as E
from app.game.engine import Tx, ability_options, hero_actions
from game.spoon_party import Dice, Party

PRAYER, WIND, SONG = "ability.healer.prayer", "ability.wanderer.second_wind", "ability.envoy.rest_song"


def party(*heroes, fight=True):
    g = Party(len(heroes), heroes=heroes, dice=Dice())
    if fight:
        t = Tx(g.pt, g.ctx)
        x, y = g.hero("a").pos.cell()
        E._spawn_encounter(t, g.pt.scene, t.defn("sp.enc.wolves1"), (x + 2, y - 2), "trial", False)
        E._refresh_combat(t)
    g.logs = []
    return g


def button(g, ability, who="a"):
    o = next(x for x in ability_options(g.pt, g.ctx, who) if x["id"] == ability)
    return o["usable"], o["reason"]


def use(g, ability, target=None, who="a"):
    return g.try_({"type": "use_ability", "hero": who, "ability": ability, **({"target": target} if target else {})})


def refused(g, ability, target, why):
    """The command that comes past the button: nothing at all has changed, nothing was told."""
    before = g.pt.model_dump_json()
    r = use(g, ability, target)
    assert not r.ok and r.rejection.code == why
    assert g.pt.model_dump_json() == before and g.logs == []


@pytest.mark.parametrize("heroes, ability, target, why", [
    (("znahar", "volhv"), PRAYER, "b", "full_health"), (("znahar", "volhv"), PRAYER, "a", "full_health"),
    (("chumak",), WIND, None, "full_health"), (("kobzar", "volhv"), SONG, None, "nobody_hurt")])
def test_healing_of_the_whole_is_refused_and_costs_nothing(heroes, ability, target, why):
    g = party(*heroes)
    assert button(g, ability) == (False, "nobody_hurt" if len(heroes) > 1 else why)
    refused(g, ability, target, why)


@pytest.mark.parametrize("heroes, ability, target", [(("znahar", "volhv"), PRAYER, "b"), (("chumak",), WIND, None), (("kobzar", "volhv"), SONG, None)])
def test_the_wounded_are_healed_no_higher_than_they_may(heroes, ability, target):
    g = party(*heroes)
    who = g.hero(target or "a")
    who.hp -= 1
    assert button(g, ability) == (True, None)
    r = use(g, ability, target)
    assert r.ok and g.hero(who.id).hp == who.max_hp and g.hero("a").cooldowns[ability] > 0
    assert [e.data["amount"] for e in g.logged("heal") if e.data["amount"]] == [1]


def test_with_one_wounded_and_one_whole_only_the_wounded_may_be_chosen():
    g = party("znahar", "volhv")
    g.hero("b").hp -= 3
    assert button(g, PRAYER) == (True, None)
    v = hero_actions(g.pt, g.ctx, "a")["abilities"][PRAYER]
    assert v["a"]["reason"] == "full_health" and v["b"]["available"]
    refused(g, PRAYER, "a", "full_health")
    assert use(g, PRAYER, "b").ok


def test_a_choice_that_has_grown_old_is_refused_at_the_moment_of_the_deed():
    g = party("znahar", "volhv")
    g.hero("b").hp -= 1
    assert hero_actions(g.pt, g.ctx, "a")["abilities"][PRAYER]["b"]["available"]
    g.hero("b").hp += 1                                       # somebody else has healed him while the finger was on its way
    refused(g, PRAYER, "b", "full_health")


def test_the_dead_do_not_count_as_wounded():
    g = party("kobzar", "volhv")
    g.hero("b").hp, g.hero("b").alive = 0, False
    assert button(g, SONG) == (False, "nobody_hurt")
    refused(g, SONG, None, "nobody_hurt")


def test_a_thing_that_only_heals_is_kept_by_the_whole():
    g = party("vityaz", "volhv")
    g.hero("a").inventory.append("sp.item.pie")

    def offered():
        carried = next(c for c in E.item_options(g.pt, g.ctx, "a")["carried"] if c["item"] == "sp.item.pie")
        return next(a for a in carried["actions"] if a["type"] == "use")

    o = offered()
    assert not o["available"] and o["reason"] in E.IDLE and not o.get("helps")
    before = g.pt.model_dump_json()
    r = g.try_({"type": "use_item", "hero": "a", "item": "sp.item.pie", "target": "a"})
    assert not r.ok and r.rejection.code == "full_health" and g.pt.model_dump_json() == before
    g.hero("a").hp -= 1
    o = offered()
    assert o["available"] and o.get("helps", ["a"]) == ["a"]
    assert g.try_({"type": "use_item", "hero": "a", "item": "sp.item.pie", "target": "a"}).ok
    assert g.hero("a").hp == g.hero("a").max_hp and "sp.item.pie" not in g.hero("a").inventory


def test_a_help_with_another_use_keeps_it():
    """Lasting effects are taken before they are needed: only what does nothing but heal at once is closed."""
    g = party("znahar", "volhv")
    t = Tx(g.pt, g.ctx)
    for d in g.ctx.catalog.defs.values():
        if getattr(d, "kind", "") not in ("ability", "consumable") or getattr(d, "attack", None) or not d.ops:
            continue
        only = all(getattr(o, "op", "") == "heal" or getattr(o, "op", "") == "apply_effect" and "heal" in o.effect for o in d.ops)
        why = fx.idle(t, list(d.ops), g.hero("a"), g.hero("b"))
        assert why is None or only, (d.id, why)
    assert fx.idle(t, list(g.ctx.catalog.get("ability.healer.blessing").ops), g.hero("a"), g.hero("b")) is None

