"""Engine defects found by the M2 balance research (E1, E2).

E1: an attack with damage 0 is a control attack (sand, a net, a howl): it applies its on-hit effects and never
wounds — no stat bonus, no critical, no minimum damage on hit.
E2: 'melee' is the weapon's category, not 'reach 1': a spear reaching 2 cells gets the melee stat bonus."""

from app.game.effects import damage_bonus

from .factory import base_defs, hero, make_version, ok, start_game

SAND = {"id": "ab.sand", "kind": "ability", "name": "Sand in the eyes", "target": "enemy", "range": 1,
        "attack": {"name": "sand", "stat": "dexterity", "range": 1, "damage": 0},
        "ops": [{"op": "apply_effect", "effect": "fx.stun", "target": "enemy"}]}
SPEAR = {"id": "wpn.spear", "kind": "weapon", "name": "Spear", "category": "melee",
         "attack": {"name": "spear", "stat": "strength", "range": 2, "damage": 3}}


def _damage(out, target):
    return sum(int(e.data.get("amount", e.data.get("damage", 0))) for e in out.logs
               if e.kind == "damage" and e.data.get("target", e.data.get("character")) == target)


def test_control_attack_never_wounds_even_on_a_critical():
    d = base_defs()
    d["cls.rogue"] = dict(d["cls.rogue"], abilities=["ab.sand"])
    v = make_version([{"id": "g", "ref": "en.brute", "cell": {"x": 2, "y": 2}}], extra_defs=[SAND], defs=d)
    from app.game.rules import BUILTIN
    rs = BUILTIN.model_copy(update={"combat": BUILTIN.combat.model_copy(update={"crit": "max_roll_double"})})
    pt, ctx = start_game(v, [hero("ann", cls="cls.rogue")], ruleset=rs)
    hp = pt.characters["s1.g"].hp
    ctx.rng.push(6, 6)                                    # a critical hit (crits on, minimum damage 1)
    pt, out = ok(pt, ctx, {"type": "use_ability", "hero": "ann", "ability": "ab.sand", "target": "s1.g"})
    check = next(e for e in out.logs if e.kind == "check" and e.data["kind"] == "attack")
    assert check.data["success"] and check.data["crit"]
    assert pt.characters["s1.g"].hp == hp and _damage(out, "s1.g") == 0
    assert "stun" in pt.characters["s1.g"].debuffs         # the control itself lands


def test_spear_reaching_two_cells_is_melee():
    d = base_defs()
    d["cls.fighter"] = dict(d["cls.fighter"], starting_items=["wpn.spear"])
    v = make_version([{"id": "g", "ref": "en.statue", "cell": {"x": 3, "y": 2}}], extra_defs=[SPEAR], defs=d)
    pt, ctx = start_game(v, [hero("bob")])
    hp = pt.characters["s1.g"].hp
    bonus = damage_bonus(ctx, pt.characters["bob"], melee=True)
    assert bonus > 0
    ctx.rng.push(5, 4)                                    # a plain hit, no critical
    pt, out = ok(pt, ctx, {"type": "attack", "hero": "bob", "target": "s1.g"})
    assert hp - pt.characters["s1.g"].hp == min(hp, 3 + bonus)
