"""Stabilization D15: an ability has an explicit use context (combat / exploration / any / passive) derived from its
structure when the author leaves it out — never from its localized name; the server refuses an ability outside its
context (a combat attack may still deliberately open an encounter) and the hero view carries the server's own list
of abilities with context, usability and the reason, so the UI shows the relevant group without guessing."""

import json
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from app.game.catalog import AbilityDef, Catalog, Definition, ability_context
from app.game.engine import Actor, ability_options, apply
from app.game.views import hero_view

from .factory import base_defs, eff, make_ctx, make_version, start_game

CORE = Path(__file__).resolve().parents[2] / "content" / "library" / "core"
P = Actor.player

EXTRA = [
    eff("fx.fury", "fury", "buff", "modifier", 1, 2, damage_mod=1),
    {"id": "ab.cry", "kind": "ability", "name": "Боевой клич", "target": "self", "range": 0,
     "ops": [{"op": "apply_effect", "effect": "fx.fury", "target": "self"}]},
    {"id": "ab.survey", "kind": "ability", "name": "Боевой осмотр", "target": "self", "range": 0, "context": "exploration",
     "ops": [{"op": "apply_effect", "effect": "fx.swift", "target": "self"}]},
]


def _game():
    d = base_defs()
    for x in EXTRA:
        d[x["id"]] = x
    pt, ctx = start_game(make_version(defs=d))
    pt.characters["ann"].abilities += ["ab.cry", "ab.survey"]
    return pt, ctx


def _opts(pt, ctx):
    return {o["id"]: o for o in ability_options(pt, ctx, "ann")}


def test_structural_context_ignores_the_name():
    pt, ctx = _game()
    o = _opts(pt, ctx)
    # "Боевой осмотр" has a combat-sounding name but is declared exploration; "Боевой клич" is combat by structure
    assert o["ab.cry"]["context"] == "combat" and o["ab.survey"]["context"] == "exploration"
    assert o["ab.rally"]["context"] == "any" and o["ab.tough"]["context"] == "passive"
    assert o["ab.tough"]["usable"] is False and o["ab.tough"]["reason"] == "passive"


def test_out_of_combat_a_combat_buff_is_refused_and_an_exploration_ability_works():
    pt, ctx = _game()
    assert not pt.combat
    o = _opts(pt, ctx)
    assert o["ab.cry"] == o["ab.cry"] | {"usable": False, "reason": "wrong_context"}
    assert o["ab.survey"]["usable"] and o["ab.rally"]["usable"]
    out = apply(pt, {"type": "use_ability", "hero": "ann", "ability": "ab.cry"}, ctx.as_actor(P("ann")))
    assert not out.ok and out.rejection.code == "wrong_context"
    out = apply(pt, {"type": "use_ability", "hero": "ann", "ability": "ab.survey"}, ctx.as_actor(P("ann")))
    assert out.ok, out.rejection


def test_in_combat_an_exploration_ability_is_refused_and_a_combat_buff_works():
    pt, ctx = _game()
    pt.combat = True                      # fixture state: an encounter is running
    o = _opts(pt, ctx)
    assert o["ab.survey"]["reason"] == "wrong_context" and o["ab.cry"]["usable"]
    out = apply(pt, {"type": "use_ability", "hero": "ann", "ability": "ab.survey"}, ctx.as_actor(P("ann")))
    assert not out.ok and out.rejection.code == "wrong_context"
    out = apply(pt, {"type": "use_ability", "hero": "ann", "ability": "ab.cry"}, ctx.as_actor(P("ann")))
    assert out.ok, out.rejection


def test_a_combat_attack_ability_is_not_blocked_outside_combat_by_context():
    """Opening an encounter with a prepared attack stays legal: only the target/range checks apply."""
    pt, ctx = _game()
    pt.characters["ann"].abilities.append("ab.bash")
    o = _opts(pt, ctx)
    assert o["ab.bash"]["context"] == "combat" and o["ab.bash"]["usable"] and o["ab.bash"]["target"] == "enemy"
    out = apply(pt, {"type": "use_ability", "hero": "ann", "ability": "ab.bash"}, ctx.as_actor(P("ann")))
    assert not out.ok and out.rejection.code == "target_required"


def test_hero_view_carries_the_ability_options():
    pt, ctx = _game()
    v = hero_view(pt, ctx, "ann", [])
    ids = [o["id"] for o in v["me"]["ability_options"]]
    assert ids == list(pt.characters["ann"].abilities)


def test_passive_and_context_must_agree():
    with pytest.raises(ValidationError):
        AbilityDef.model_validate({"id": "ab.x", "kind": "ability", "name": "X", "target": "self", "range": 0,
                                   "passive": True, "context": "combat"})
    with pytest.raises(ValidationError):
        AbilityDef.model_validate({"id": "ab.y", "kind": "ability", "name": "Y", "target": "self", "range": 0,
                                   "context": "passive"})


def test_every_corpus_ability_declares_the_context_its_structure_gives():
    ta = TypeAdapter(Definition)
    defs = {}
    for kind in ("ability", "effect"):
        for raw in json.loads((CORE / f"{kind}.json").read_text(encoding="utf-8")):
            defs[raw["id"]] = ta.validate_python(raw)
    cat = Catalog(defs=defs)
    abilities = [d for d in defs.values() if isinstance(d, AbilityDef)]
    assert abilities
    for d in abilities:
        assert d.context is not None, d.id
        assert ability_context(d.model_copy(update={"context": None}), cat) == d.context, d.id
