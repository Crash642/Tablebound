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
    assert not o["available"] and o["reason"] in E.IDLE and o.get("idle", {"a": "full_health"})["a"] == "full_health"
    before = g.pt.model_dump_json()
    r = g.try_({"type": "use_item", "hero": "a", "item": "sp.item.pie", "target": "a"})
    assert not r.ok and r.rejection.code == "full_health" and g.pt.model_dump_json() == before
    g.hero("a").hp -= 1
    o = offered()
    assert o["available"] and "a" not in o.get("idle", {})
    assert g.try_({"type": "use_item", "hero": "a", "item": "sp.item.pie", "target": "a"}).ok
    assert g.hero("a").hp == g.hero("a").max_hp and "sp.item.pie" not in g.hero("a").inventory


def test_a_help_with_another_use_keeps_it():
    """Lasting effects are taken before they are needed: only what does nothing but heal at once is closed."""
    g = party("znahar", "volhv")
    t = Tx(g.pt, g.ctx)
    for d in g.ctx.catalog.defs.values():
        if getattr(d, "kind", "") not in ("ability", "consumable") or getattr(d, "attack", None) or not d.ops:
            continue
        lasting = [o for o in d.ops if o.op not in ("heal", "apply_effect") or o.op == "apply_effect" and g.ctx.catalog.get(o.effect).effect.mode != "instant"]
        assert (fx.idle(t, list(d.ops), g.hero("a"), g.hero("b")) is None) == bool(lasting), d.id
    assert fx.idle(t, list(g.ctx.catalog.get("ability.healer.blessing").ops), g.hero("a"), g.hero("b")) is None



# ------------------------------------------------------------------ cleansing

LIFT, CALM = "ability.healer.lift_curse", "ability.scout.inner_calm"
WEAK, CURSE, SLOW, ROOT, SILENCE = "effect.weakness.weak", "effect.curse.weak", "effect.slow.weak", "effect.root.weak", "effect.silence.weak"


def ill(g, who, *effects):
    """States laid by the rules themselves."""
    t = Tx(g.pt, g.ctx)
    for e in effects:
        assert fx.apply_effect(t, g.hero(who), e, None), e
    g.logs = []
    return g


def lifted(g):
    return [(e.data["target"], e.data["canonical"], e.data["reason"]) for e in g.logged("status_ended")]


def test_a_cleansing_with_nothing_to_lift_is_refused_and_costs_nothing():
    g = party("znahar", "volhv")
    assert button(g, LIFT) == (False, "nothing_to_lift")
    refused(g, LIFT, "b", "nothing_to_lift")
    ill(g, "b", SLOW)                                          # it is ill with what this help does not lift
    assert button(g, LIFT) == (False, "nothing_to_lift")
    refused(g, LIFT, "b", "nothing_to_lift")


def test_a_cleansing_lifts_what_is_really_there_and_names_it():
    g = ill(party("znahar", "volhv"), "b", WEAK, CURSE)
    assert button(g, LIFT) == (True, None)
    assert hero_actions(g.pt, g.ctx, "a")["abilities"][LIFT]["a"]["reason"] == "nothing_to_lift"
    assert set(g.hero("b").debuffs) == {"weakness", "curse"}
    assert use(g, LIFT, "b").ok
    assert not g.hero("b").debuffs and sorted(lifted(g)) == [("b", "curse", "cleansed"), ("b", "weakness", "cleansed")]


def test_a_thing_that_heals_and_lifts_works_for_either():
    g = party("vityaz")
    a, c = g.hero("a"), g.ctx.catalog
    both = [*c.get(WIND).ops, c.get(LIFT).ops[0].model_copy(update={"target": "self"})]
    assert fx.idle(Tx(g.pt, g.ctx), both, a, a) == "no_need"
    ill(g, "a", WEAK)
    assert fx.idle(Tx(g.pt, g.ctx), both, a, a) is None
    a.debuffs.clear()
    a.hp -= 1
    assert fx.idle(Tx(g.pt, g.ctx), both, a, a) is None


# ------------------------------------------------------------------ the calm that lifts a silence works in silence

def held(g, who, *effects):
    """By the rules a second control does not come upon the first, so several at once are laid by hand."""
    for e in effects:
        one = ill(party("plastun"), "a", e).hero("a").debuffs
        g.hero(who).debuffs.update(one)
    g.logs = []
    return g


@pytest.mark.parametrize("effects", [(SILENCE,), (SILENCE, SLOW), (SILENCE, ROOT), (SILENCE, SLOW, ROOT)])
def test_the_inner_calm_lifts_the_silence_it_is_made_for(effects):
    g = held(party("plastun"), "a", *effects)
    assert fx.has_control(g.hero("a"), "silence") and len(g.hero("a").debuffs) == len(effects)
    assert button(g, CALM) == (True, None)
    assert use(g, CALM).ok
    assert not g.hero("a").debuffs and {why for *_, why in lifted(g)} == {"cleansed"} and len(lifted(g)) == len(effects)
    assert not fx.has_control(g.hero("a"), "silence") and g.hero("a").cooldowns[CALM] > 0


def test_the_silence_closes_everything_else():
    for hero in ("plastun", "znahar", "volhv", "chumak", "kobzar", "vityaz"):
        g = held(party(hero, "lovchiy"), "a", SILENCE)
        g.hero("b").hp -= 3
        g.hero("a").hp -= 3
        foe = next(iter(g.pt.enemies())).id
        for o in ability_options(g.pt, g.ctx, "a"):
            if o["context"] == "passive" or o["id"] == CALM:
                continue
            assert not o["usable"], o["id"]
            before = g.pt.model_dump_json()
            r = use(g, o["id"], foe if o["target"] == "enemy" else None if o["target"] in ("self", "party") else "b")
            assert not r.ok and r.rejection.code in ("silenced", "wrong_context") and g.pt.model_dump_json() == before, (o["id"], r.rejection)


def test_the_calm_in_silence_obeys_the_other_rules():
    g = held(party("plastun", "volhv"), "a", SILENCE)
    g.hero("a").cooldowns[CALM] = 2
    refused(g, CALM, None, "cooldown")
    g.hero("a").cooldowns.clear()
    g.do({"type": "end_turn", "hero": "a"})
    g.logs = []
    assert not use(g, CALM).ok and "silence" in g.hero("a").debuffs                     # it is somebody else's turn
    g = held(party("plastun", "volhv"), "a", SILENCE)
    g.hero("a").hp, g.hero("a").alive = 0, False
    assert not use(g, CALM).ok and button(g, CALM)[0] is False


def test_a_calm_that_does_not_name_this_silence_or_needs_a_throw_stays_closed():
    g = held(party("plastun"), "a", SILENCE)
    d, a = g.ctx.catalog.get(CALM), g.hero("a")
    assert not fx.silenced(g.ctx, a, d)
    assert fx.silenced(g.ctx, a, g.ctx.catalog.get(LIFT))
    assert fx.silenced(g.ctx, a, d.model_copy(update={"target": "ally"}))
    a.debuffs["silence"].canonical = "dumbness"
    assert fx.silenced(g.ctx, a, d)


# ------------------------------------------------------------------ what the log says of dice

@pytest.mark.parametrize("hero, ability, attack", [("shield", "ability.guardian.shield_bash", True), ("shield", "ability.guardian.stance", False)])
def test_the_log_says_whether_dice_decide(hero, ability, attack):
    g = party(hero)
    foe = next(iter(g.pt.enemies()))
    x, y = g.hero("a").pos.cell()
    foe.pos.x, foe.pos.y = x + 1, y
    assert use(g, ability, foe.id if attack else None).ok
    e = g.logged("ability")[0]
    assert e.data["rolls"] is attack and e.audience == "all" and bool(g.logged("check")) is attack


def test_the_bot_of_the_checks_knows_every_kind_of_healing():
    g = party("znahar")
    assert g._heals(PRAYER) and g._heals(WIND) and g._heals(SONG)                 # said by an effect, said outright
    assert not g._heals(LIFT) and not g._heals("ability.healer.blessing") and not g._heals("ability.guardian.shield_bash")
