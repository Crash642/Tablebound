"""Re-audit of 5b9ff77 (Astra), F16/F08: a foe behind a door nobody can open does not hold an optional fight.

Before: ``reach.may_stop_blocking`` treated any object with SOME interaction leading to a non-blocking state as
passable, whatever that interaction needs. A ring of walls with one door that only an iron key unlocks, no key in
the party, none anywhere it can get, no ranged strike: the party stood next to the exit and «combat_in_progress»
refused it for ever (12 turns, positions and HP unchanged, the attack ``out_of_range``).

Now an interaction counts only when its requirements can be met: the key group / ``has_item`` condition / required
tool must be among the items the party holds or can pick up in the area it can walk to (the room behind the same
door does not count). A key the party really holds or can pick up, a ranged enemy, a hero with a ranged strike keep
the fight real. The validator judges a required «defeat» target with the items the campaign can give at all.
"""

from __future__ import annotations

from app.game.engine import build_catalog
from app.game.validate import validate_campaign

from .test_audit_codex_f08 import ARCHER, CAGED, GAP_RING, ring_world, start_w
from .world_factory import must, refuse

KEYDOOR = {"id": "obj.keydoor", "kind": "world_object", "name": "Iron door", "subtype": "door",
           "states": ["locked", "open"], "initial_state": "locked", "blocks_movement": {"locked": True, "open": False},
           "interactions": [{"action": "unlock", "from_states": ["locked"], "to_state": "open",
                             "open_group": "grp.key"}]}
DOOR = {"id": "door", "ref": "obj.keydoor", "cell": {"x": 3, "y": 2}}
ROOM = ["..........",            # a wider ring: interior (4,2),(5,2); the door stands in the gap at (3,2)
        "...####...",
        "......#...",
        "...####...",
        "..........",
        ".........."]
KILL = {"id": "q.kill", "kind": "quest", "name": "Kill it", "activation": "initial", "optional": False,
        "objective": {"type": "defeat", "target": "en.goblin", "count": 1}}


def test_f16_a_door_no_one_can_open_does_not_hold_the_party():
    pt, ctx, _ = start_w(ring_world([CAGED, DOOR], mask=GAP_RING, extra_defs=[KEYDOOR]))
    assert pt.combat is False
    for _ in range(12):
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
        assert pt.combat is False
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"})
    assert pt.scene == "s2"


def test_f16_a_key_the_party_can_pick_up_keeps_the_fight():
    key = {"id": "key", "ref": "key.iron", "cell": {"x": 1, "y": 1}}
    pt, ctx, _ = start_w(ring_world([CAGED, DOOR, key], mask=GAP_RING, extra_defs=[KEYDOOR]))
    assert pt.combat is True
    refuse(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"}, "combat_in_progress")


def test_f16_a_key_in_the_heros_pack_keeps_the_fight():
    from app.game.engine import Tx, _refresh_combat
    pt, ctx, _ = start_w(ring_world([CAGED, DOOR], mask=GAP_RING, extra_defs=[KEYDOOR]))
    tx = Tx(pt.model_copy(deep=True), ctx)
    tx.pt.characters["ann"].inventory.append("key.iron")
    _refresh_combat(tx)
    assert tx.pt.combat is True


def test_f16_a_key_lying_behind_the_same_door_does_not_count():
    inside = {"id": "key", "ref": "key.iron", "cell": {"x": 4, "y": 2}}
    gob = {"id": "caged", "ref": "en.goblin", "cell": {"x": 5, "y": 2}}
    pt, ctx, _ = start_w(ring_world([gob, DOOR, inside], mask=ROOM, extra_defs=[KEYDOOR]))
    assert pt.combat is False


def test_f16_a_ranged_enemy_behind_the_door_is_a_real_fight():
    archer = {"id": "caged", "ref": "enemy.archer", "cell": {"x": 4, "y": 2}}
    pt, ctx, _ = start_w(ring_world([archer, DOOR], mask=GAP_RING, extra_defs=[KEYDOOR, ARCHER]))
    assert pt.combat is True


def test_f16_a_hero_with_a_ranged_strike_makes_it_real():
    flask = {"id": "flask", "ref": "bomb.fire", "cell": {"x": 1, "y": 1}}
    pt, ctx, _ = start_w(ring_world([CAGED, DOOR, flask], mask=GAP_RING, extra_defs=[KEYDOOR]))
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 1, "y": 1})
    pt, out = must(pt, ctx, {"type": "take_item", "hero": "ann", "object": "flask"})
    assert pt.combat is True


def _issues(v):
    return validate_campaign(v.campaign, v.maps, build_catalog(v))


def test_f16_validator_a_required_target_behind_a_door_without_any_key_is_an_error():
    v = ring_world([CAGED, DOOR], mask=GAP_RING, extra_defs=[KEYDOOR, KILL], campaign_quests=[{"quest": "q.kill"}])
    got = {(i.level, i.code) for i in _issues(v) if i.code.startswith("enemy_out_of_reach")}
    assert ("error", "enemy_out_of_reach_required") in got, got


def test_f16_validator_the_same_with_a_key_in_the_campaign_is_fine():
    key = {"id": "key", "ref": "key.iron", "cell": {"x": 1, "y": 1}}
    v = ring_world([CAGED, DOOR, key], mask=GAP_RING, extra_defs=[KEYDOOR, KILL],
                   campaign_quests=[{"quest": "q.kill"}])
    assert not [i for i in _issues(v) if i.code.startswith("enemy_out_of_reach")]
