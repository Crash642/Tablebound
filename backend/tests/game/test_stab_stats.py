"""Stabilization D13: no effective stat is ever negative — class penalties are paid from the base budget at creation
(base >= -modifier), gear and effects clamp at the ruleset floor 0 and restore exactly when removed, enemies and every
corpus template/class combination are non-negative, and an old save with an impossible negative base still yields 0."""

import json
from pathlib import Path

import pytest

from app.game.effects import effective_stats, max_hp_for
from app.game.engine import Actor, apply, new_playthrough
from app.game.rules import BUILTIN, STATS
from app.game.state import Playthrough, StatusInst
from app.play.lobby import auto_stats, validate_stats
from app.store.errors import Invalid

from .factory import STATS_OK, base_defs, eff, hero, make_ctx, make_version

CORE = Path(__file__).resolve().parents[2] / "content" / "library" / "core"
P = Actor.player

BRUTE = {"id": "cls.brute", "kind": "class", "name": "Brute", "stat_mods": {"strength": 2, "intellect": -1}}
DULL = {"id": "gear.dull", "kind": "gear", "name": "Dull Helm", "slot": "accessory", "stat_mods": {"intellect": -2}}
FOG = eff("fx.fog", "fog", "debuff", "modifier", 1, 3, stat_mods={"intellect": -3})


def _world():
    d = base_defs()
    for x in (BRUTE, DULL, FOG):
        d[x["id"]] = x
    return make_version(defs=d)


def _start(stats, cls="cls.brute"):
    ctx = make_ctx(_world())
    pt = new_playthrough(ctx, "pt-s", "solo", seed=3)
    return apply(pt, {"type": "start", "heroes": [hero("ann", cls, base_stats=stats)]}, ctx), ctx


def _stats(**kw):
    s = {k: 0 for k in STATS}
    s.update(kw)
    return s


def test_creation_refuses_a_class_penalty_on_an_empty_stat_and_accepts_a_covered_one():
    out, _ = _start(_stats(strength=4, dexterity=3, endurance=3))          # intellect 0, brute -1
    assert not out.ok and out.rejection.code == "invalid_hero" and "intellect" in out.rejection.message
    out, ctx = _start(_stats(strength=4, dexterity=2, endurance=3, intellect=1))
    assert out.ok, out.rejection
    eff_ = effective_stats(ctx, out.state.characters["ann"])
    assert eff_["intellect"] == 0 and eff_["strength"] == 6 and min(eff_.values()) >= 0


def test_gear_and_effect_penalties_clamp_at_zero_and_restore_exactly():
    out, ctx = _start(_stats(strength=3, dexterity=2, endurance=3, intellect=2))   # effective intellect 1
    pt = out.state
    ch = pt.characters["ann"]
    ch.inventory.append("gear.dull")
    assert effective_stats(ctx, ch)["intellect"] == 1
    r = apply(pt, {"type": "equip", "hero": "ann", "item": "gear.dull"}, ctx.as_actor(P("ann")))
    assert r.ok, r.rejection
    assert effective_stats(ctx, r.state.characters["ann"])["intellect"] == 0            # 1 - 2 clamps at 0
    r2 = apply(r.state, {"type": "unequip", "hero": "ann", "slot": "accessory"}, ctx.as_actor(P("ann")))
    assert r2.ok, r2.rejection
    ch = r2.state.characters["ann"]
    assert effective_stats(ctx, ch)["intellect"] == 1                                    # no drift after removal
    ch.debuffs["fog"] = StatusInst(ref="fx.fog", canonical="fog", polarity="debuff", mode="modifier", potency=1,
                                   remaining=3)
    assert effective_stats(ctx, ch)["intellect"] == 0
    del ch.debuffs["fog"]
    assert effective_stats(ctx, ch)["intellect"] == 1


def test_an_old_save_with_a_negative_base_rehydrates_to_floor_zero():
    """Saves made before D13 could hold base 0 under a -1 class penalty; reloading never shows a negative stat and
    max HP is computed from the clamped value."""
    out, ctx = _start(_stats(strength=4, dexterity=2, endurance=3, intellect=1))
    raw = json.loads(out.state.model_dump_json())
    raw["characters"]["ann"]["base_stats"]["intellect"] = 0
    pt = Playthrough.model_validate(raw)
    ch = pt.characters["ann"]
    assert effective_stats(ctx, ch)["intellect"] == 0
    assert max_hp_for(ctx, {**ch.base_stats, "endurance": -9}, "cls.brute") >= 1


def test_the_ruleset_floor_is_zero_even_if_a_file_says_otherwise():
    assert BUILTIN.stats.effective_min == -1 and BUILTIN.stats.floor == 0


@pytest.mark.parametrize("mods", [{}, {"intellect": -1}, {"strength": 2, "luck": -1, "perception": -1}])
def test_lobby_auto_stats_cover_every_penalty_and_validate_refuses_uncovered(mods):
    rules = {"base_min": BUILTIN.stats.base_min, "base_max": BUILTIN.stats.base_max, "budget": BUILTIN.stats.budget}
    s = auto_stats(rules, mods)
    validate_stats(rules, s, mods)
    assert all(s[k] + mods.get(k, 0) >= 0 for k in STATS) and sum(s.values()) <= rules["budget"]
    for k, m in mods.items():
        if m < 0:
            with pytest.raises(Invalid) as e:
                validate_stats(rules, {**s, k: 0}, mods)
            assert e.value.code == "stat_below_class_penalty"


def _core(kind):
    return json.loads((CORE / f"{kind}.json").read_text(encoding="utf-8"))


def test_every_corpus_hero_template_and_enemy_is_non_negative():
    classes = {c["id"]: c for c in _core("class")}
    heroes = _core("hero_template")
    assert heroes
    for h in heroes:
        mods = classes[h["class_id"]]["stat_mods"]
        assert sum(h["base_stats"].values()) == 10, h["id"]
        assert all(h["base_stats"][s] + mods.get(s, 0) >= 0 for s in STATS), h["id"]
    for e in _core("enemy"):
        assert min(e["body"]["stats"].values()) >= 0, e["id"]


def test_every_class_with_every_minimal_legal_allocation_stays_non_negative():
    """Enumerates, per class, all allocations of the budget's last points onto the covered minimum: the engine
    accepts each and no effective stat is negative."""
    rules = {"base_min": BUILTIN.stats.base_min, "base_max": BUILTIN.stats.base_max, "budget": BUILTIN.stats.budget}
    for c in _core("class"):
        mods = c["stat_mods"]
        base = {s: max(rules["base_min"], -mods.get(s, 0)) for s in STATS}
        left = rules["budget"] - sum(base.values())
        assert left >= 0, c["id"]
        for s in STATS:
            alloc = dict(base)
            alloc[s] = min(rules["base_max"], alloc[s] + left)
            validate_stats(rules, alloc, mods)
            assert all(alloc[k] + mods.get(k, 0) >= 0 for k in STATS), (c["id"], s)


def test_creation_rejection_is_exhaustive_over_one_penalised_stat():
    for v in range(0, 4):                       # budget stays 10: the points move between strength and intellect
        out, _ = _start({**STATS_OK, "intellect": v, "strength": 4 - v})
        assert out.ok == (v >= 1), (v, out.rejection)
