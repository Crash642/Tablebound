"""Independent audit (Codex, adc84fe) F08: an enemy nobody can ever fight never locks the party in combat, and the
publish validator flags it. Reproduces the audit's wall.py (a goblin in a solid ring next to the exit); the ranged,
door and never-opening-blocker cases pin the rule both ways. The negative cases failed before the fix."""

from __future__ import annotations

import pytest

from app.game import effects as fx
from app.game.builtin_campaigns import load_builtin, publish_builtin
from app.game.engine import Tx, apply, build_catalog, new_playthrough
from app.game.validate import validate_campaign

from .factory import hero
from .world_factory import kinds, make_world, map_def, must, refuse, scene, world_ctx

# ============================================================================ F08 runtime

RING = ["..........",
        "...###....",
        "...#.#....",
        "...###....",
        "..........",
        ".........."]
GAP_RING = ["..........",     # the same ring with a gap at (3,2) where a door / a grate stands
            "...###....",
            ".....#....",
            "...###....",
            "..........",
            ".........."]
CAGED = {"id": "caged", "ref": "en.goblin", "cell": {"x": 4, "y": 2}}
ARCHER = {"id": "enemy.archer", "kind": "enemy", "name": "Archer", "subtype": "goblin", "role": "minion",
          "body": {"stats": {"strength": 1, "dexterity": 1, "endurance": 0}, "hp": 6,
                   "attacks": [{"name": "bow", "stat": "dexterity", "range": 3, "damage": 2}]},
          "behaviour": {"profile": "aggressive", "weights": {"attack": 6, "hold": 1}}}
GRATE = {"id": "obj.grate", "kind": "world_object", "name": "Iron grate", "subtype": "obstacle",
         "states": ["shut"], "initial_state": "shut", "blocks_movement": {"shut": True}}


def ring_world(placements, mask=RING, extra_defs=None, quests=None, campaign_quests=None):
    m = map_def(mask=mask)
    m["points"][1]["cell"] = {"x": 1, "y": 3}          # the exit right next to the start (audit wall.py)
    v = make_world([scene(placements=placements), scene("s2", role="terminal", outcome="victory")], maps=[m],
                   extra_defs=extra_defs, quests=campaign_quests,
                   transitions=[dict(id="t", from_scene="s1", to_scene="s2", from_point="out", to_point="in")])
    return v


def start_w(v, heroes=None, death_mode="permadeath", mode="no_gm"):
    ctx = world_ctx(v)
    pt = new_playthrough(ctx, "pt-a", mode, seed=7)
    out = apply(pt, {"type": "start", "heroes": heroes or [hero("ann")], "dice_mode": "digital",
                     "death_mode": death_mode}, ctx)
    assert out.ok, out.rejection
    return out.state, ctx, out


def test_f08_a_walled_off_melee_enemy_does_not_hold_the_party_in_combat():
    """Audit wall.py: a goblin inside a solid ring three cells away; before the fix combat started by sight and the
    exit was refused as combat_in_progress for ever."""
    pt, ctx, out = start_w(ring_world([CAGED]))
    assert "enemy_spotted" in kinds(out) and "enemy_out_of_reach" in kinds(out)
    assert pt.combat is False and pt.characters["s1.caged"].engaged
    for _ in range(3):
        pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
        assert "turn_started" not in [e.kind for e in out.logs if e.data.get("character") == "s1.caged"]
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"})
    assert pt.scene == "s2"


def test_f08_a_ranged_enemy_behind_walls_is_a_real_fight():
    """No line of sight in the engine: an archer in the ring can shoot over it — the party may not walk away."""
    pt, ctx, _ = start_w(ring_world([{"id": "archer", "ref": "enemy.archer", "cell": {"x": 4, "y": 2}}],
                                    extra_defs=[ARCHER]))
    assert pt.combat is True
    refuse(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"}, "combat_in_progress")


def test_f08_a_hero_with_a_ranged_strike_makes_it_a_real_fight():
    v = ring_world([CAGED, {"id": "flask", "ref": "bomb.fire", "cell": {"x": 1, "y": 1}}])
    pt, ctx, _ = start_w(v)
    assert pt.combat is False
    pt, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 1, "y": 1})
    pt, out = must(pt, ctx, {"type": "take_item", "hero": "ann", "object": "flask"})
    # the flask reaches 3 cells: from (2,2) the caged goblin at (4,2) is in range — the stand-off became a fight
    assert pt.combat is True and "combat_started" in kinds(out)
    refuse(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"}, "combat_in_progress")


def test_f08_an_openable_door_in_the_wall_keeps_the_fight():
    door = {"id": "door", "ref": "obj.door", "cell": {"x": 3, "y": 2}}
    pt, ctx, _ = start_w(ring_world([CAGED, door], mask=GAP_RING))
    assert pt.combat is True                       # the party can open the door: the goblin is reachable


def test_f08_a_blocker_that_never_opens_is_a_wall():
    grate = {"id": "grate", "ref": "obj.grate", "cell": {"x": 3, "y": 2}}
    pt, ctx, _ = start_w(ring_world([CAGED, grate], mask=GAP_RING, extra_defs=[GRATE]))
    assert pt.combat is False
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"})


def test_f08_combat_ends_with_a_reason_when_the_only_reachable_foe_falls():
    """A real fight next to the party plus a walled-off goblin: when the reachable one dies the stand-off does not
    keep the party in combat (before: combat lasted while ANY engaged enemy lived)."""
    near = {"id": "near", "ref": "en.goblin", "cell": {"x": 1, "y": 4}}
    pt, ctx, _ = start_w(ring_world([CAGED, near]))
    assert pt.combat is True
    tx = Tx(pt.model_copy(deep=True), ctx)
    fx.kill(tx, tx.pt.characters["s1.near"], None)
    from app.game.engine import _refresh_combat
    _refresh_combat(tx)
    assert tx.pt.combat is False
    ended = next(e for e in tx.logs if e.kind == "combat_ended")
    assert ended.data["reason"] == "out_of_reach" and ended.data["enemies"] == ["s1.caged"]


# ============================================================================ F08 validator


def _issues(v):
    return validate_campaign(v.campaign, v.maps, build_catalog(v))


def test_f08_validator_flags_a_walled_off_enemy():
    codes = [(i.level, i.code, i.ref) for i in _issues(ring_world([CAGED]))]
    assert ("warning", "enemy_out_of_reach", "caged") in codes


@pytest.mark.parametrize("extra,defs", [
    ({"id": "door", "ref": "obj.door", "cell": {"x": 3, "y": 2}}, []),          # a door the party can open
    (None, [ARCHER]),                                                           # it shoots over the wall
])
def test_f08_validator_accepts_doors_and_ranged_enemies(extra, defs):
    pl = [CAGED] if not defs else [{"id": "caged", "ref": "enemy.archer", "cell": {"x": 4, "y": 2}}]
    if extra:
        pl.append(extra)
    v = ring_world(pl, mask=GAP_RING if extra else RING, extra_defs=defs)
    assert not [i for i in _issues(v) if i.code.startswith("enemy_out_of_reach")]


def test_f08_validator_flags_a_never_opening_blocker_and_a_required_target():
    grate = {"id": "grate", "ref": "obj.grate", "cell": {"x": 3, "y": 2}}
    q = {"id": "q.kill", "kind": "quest", "name": "Kill it", "activation": "initial", "optional": False,
         "objective": {"type": "defeat", "target": "en.goblin", "count": 1}}
    v = ring_world([CAGED, grate], mask=GAP_RING, extra_defs=[GRATE, q], campaign_quests=[{"quest": "q.kill"}])
    got = [(i.level, i.code) for i in _issues(v) if i.code.startswith("enemy_out_of_reach")]
    assert ("warning", "enemy_out_of_reach") in got and ("error", "enemy_out_of_reach_required") in got


@pytest.mark.parametrize("cid", ["witches", "shadow_kingdom"])
def test_f08_shipped_campaigns_have_no_walled_off_enemy(cid):
    v = publish_builtin(load_builtin(cid))
    assert not [i for i in _issues(v) if i.code.startswith("enemy_out_of_reach")]
