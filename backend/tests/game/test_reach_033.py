"""0.3.3, E2 — an optional foe behind a door whose key lies in a chest nobody can open.

Before: ``engine._items_near`` counted everything a chest next to the party holds, whether or not the chest can ever
be opened. The iron key inside a locked chest (no key of the chest anywhere) made the iron door «openable», the door
kept the goblin behind it «reachable», and ``combat_in_progress`` held the party for ever: twelve passed turns and a
reloaded save changed nothing. The same happened when every hero had already failed the only check on the door.

Now what lies inside a container counts only when a chain of actions somebody can perform opens it, and a risky
action counts only while somebody may still try it. Doors are never opened for free: the fight comes back as soon as
the party gets what it needs. Every control below keeps the fight.
"""

from __future__ import annotations

import pytest

from app.game.engine import Tx, _refresh_combat, build_catalog, interaction_options
from app.game.state import Playthrough
from app.game.validate import validate_campaign

from .test_audit_codex_f08 import ARCHER, CAGED, GAP_RING, ring_world, start_w
from .test_audit_f16 import DOOR, KEYDOOR
from .world_factory import hero, must, refuse

BRASS = [{"id": "key.brass", "kind": "item", "name": "Brass key"},
         {"id": "grp.brass", "kind": "group", "name": "Brass keys", "purpose": "open", "members": ["key.brass"]}]
VAULT = {"id": "obj.vault", "kind": "world_object", "name": "Locked chest", "subtype": "container",
         "states": ["locked", "closed", "open"], "initial_state": "locked",
         "interactions": [{"action": "unlock", "from_states": ["locked"], "to_state": "closed", "open_group": "grp.brass"},
                          {"action": "open", "from_states": ["closed"], "to_state": "open"},
                          {"action": "close", "from_states": ["open"], "to_state": "closed"}]}
CHEST = {"id": "chest", "ref": "obj.vault", "cell": {"x": 1, "y": 1}, "contents": ["key.iron"]}
KILL = {"id": "q.kill", "kind": "quest", "name": "Kill it", "activation": "initial", "optional": False,
        "objective": {"type": "defeat", "target": "en.goblin", "count": 1}}
TRAVEL = {"type": "travel", "hero": "ann", "transition": "t"}


def sealed(*more, defs=(), chest=CHEST, door=DOOR, foe=CAGED, **kw):
    """The goblin's ring with an iron door; its only key lies in the locked chest next to the start."""
    return ring_world([foe, door, chest, *more], mask=GAP_RING, extra_defs=[KEYDOOR, VAULT, *BRASS, *defs], **kw)


def passes(pt, ctx, n):
    for _ in range(n):
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    return pt


# ====================================================================== the audit's story


def test_e2_a_key_in_a_chest_nobody_can_open_does_not_hold_the_party():
    pt, ctx, _ = start_w(sealed())
    assert pt.combat is False
    pt = passes(pt, ctx, 12)
    assert pt.combat is False
    pt, _ = must(pt, ctx, TRAVEL)
    assert pt.scene == "s2"


def test_e2_a_game_saved_inside_the_false_fight_is_released_after_loading():
    """A published story and its saves stay as they are: the engine judges the same state again."""
    pt, ctx, _ = start_w(sealed())
    stuck = pt.model_copy(deep=True)
    stuck.combat = True                                     # what 0.3.2 wrote to the save
    loaded = Playthrough.model_validate_json(stuck.model_dump_json())
    assert loaded.combat is True
    loaded, out = must(loaded, ctx, {"type": "end_turn", "hero": "ann"})
    assert loaded.combat is False
    ended = next(e for e in out.logs if e.kind == "combat_ended")
    assert ended.data["reason"] == "out_of_reach" and ended.data["enemies"] == ["s1.caged"]
    assert loaded.scenes["s1"].objects["door"].state == "locked"          # nothing opened for free
    assert loaded.scenes["s1"].objects["chest"].contents == ["key.iron"]
    must(loaded, ctx, TRAVEL)


def test_e2_the_fight_comes_back_with_the_way_to_the_key():
    pt, ctx, _ = start_w(sealed())
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("key.brass")
    tx = Tx(pt, ctx)
    _refresh_combat(tx)
    assert tx.pt.combat is True


# ====================================================================== chains and cycles


def test_e2_a_ring_of_chests_each_holding_the_others_key_opens_nothing():
    second = {"id": "obj.vault2", "kind": "world_object", "name": "Iron-bound chest", "subtype": "container",
              "states": ["locked", "open"], "initial_state": "locked",
              "interactions": [{"action": "open", "from_states": ["locked"], "to_state": "open", "open_group": "grp.key"}]}
    other = {"id": "chest2", "ref": "obj.vault2", "cell": {"x": 1, "y": 3}, "contents": ["key.brass"]}
    pt, ctx, _ = start_w(sealed(other, defs=[second]))
    assert pt.combat is False                               # brass in the iron chest, iron in the brass chest


def test_e2_a_long_chain_that_starts_on_the_floor_keeps_the_fight():
    key = {"id": "brass", "ref": "key.brass", "cell": {"x": 0, "y": 4}}
    pt, ctx, _ = start_w(sealed(key))
    assert pt.combat is True                                # floor -> chest -> door -> goblin
    refuse(pt, ctx, TRAVEL, "combat_in_progress")


@pytest.mark.parametrize("action,to_state,fight", [
    ({"action": "take"}, None, True),                       # taking what is inside needs no lid
    ({"action": "force", "check": {"stat": "strength", "difficulty": "hard"}, "to_state": "open"}, "open", True),
    ({"action": "read"}, None, False),                      # an inscription opens nothing
])
def test_e2_any_other_way_into_the_chest_counts(action, to_state, fight):
    vault = {**VAULT, "interactions": [*VAULT["interactions"], {"from_states": ["locked"], **action}]}
    pt, ctx, _ = start_w(ring_world([CAGED, DOOR, CHEST], mask=GAP_RING, extra_defs=[KEYDOOR, vault, *BRASS]))
    assert pt.combat is fight


def test_e2_a_gift_of_an_action_nobody_can_perform_does_not_count():
    altar = {"id": "obj.well", "kind": "world_object", "name": "Well", "subtype": "story_object",
             "states": ["shut", "open"], "initial_state": "shut",
             "interactions": [{"action": "unlock", "from_states": ["shut"], "to_state": "open", "open_group": "grp.brass"},
                              {"action": "search", "from_states": ["open"], "ops": [{"op": "give_item", "item": "key.iron"}]}]}
    well = {"id": "well", "ref": "obj.well", "cell": {"x": 1, "y": 1}}
    pt, ctx, _ = start_w(ring_world([CAGED, DOOR, well], mask=GAP_RING, extra_defs=[KEYDOOR, altar, *BRASS]))
    assert pt.combat is False
    pt, ctx, _ = start_w(ring_world([CAGED, DOOR, {**well, "state": "open"}], mask=GAP_RING,
                                    extra_defs=[KEYDOOR, altar, *BRASS]))
    assert pt.combat is True


def test_e2_an_action_that_takes_something_nobody_has_does_not_count():
    lock = {**KEYDOOR, "id": "obj.offer", "interactions": [
        {"action": "use", "from_states": ["locked"], "to_state": "open", "ops": [{"op": "remove_item", "item": "key.brass"}]}]}
    door = {**DOOR, "ref": "obj.offer"}
    pt, ctx, _ = start_w(ring_world([CAGED, door], mask=GAP_RING, extra_defs=[lock, *BRASS]))
    assert pt.combat is False
    pt, ctx, _ = start_w(ring_world([CAGED, door, {"id": "brass", "ref": "key.brass", "cell": {"x": 1, "y": 1}}],
                                    mask=GAP_RING, extra_defs=[lock, *BRASS]))
    assert pt.combat is True


# ====================================================================== controls: the fight stays


def test_e2_control_the_key_on_the_floor():
    key = {"id": "key", "ref": "key.iron", "cell": {"x": 1, "y": 3}}
    pt, ctx, _ = start_w(sealed(key))
    assert pt.combat is True
    refuse(passes(pt, ctx, 1), ctx, TRAVEL)


def test_e2_control_the_chest_already_open():
    pt, ctx, _ = start_w(sealed(chest={**CHEST, "state": "open"}))
    assert pt.combat is True


def test_e2_control_a_strike_from_afar_either_way():
    archer = {"id": "caged", "ref": "enemy.archer", "cell": {"x": 4, "y": 2}}
    pt, ctx, _ = start_w(sealed(foe=archer, defs=[ARCHER]))
    assert pt.combat is True                                # it shoots over the wall
    pt, ctx, _ = start_w(sealed())
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("bomb.fire")      # the hero throws over the wall
    tx = Tx(pt, ctx)
    _refresh_combat(tx)
    assert tx.pt.combat is True


def test_e2_control_a_temporary_obstacle():
    crate = {"id": "obj.crate", "kind": "world_object", "name": "Crate", "subtype": "obstacle",
             "states": ["whole", "broken"], "initial_state": "whole", "blocks_movement": {"whole": True, "broken": False},
             "interactions": [{"action": "force", "from_states": ["whole"], "to_state": "broken",
                               "check": {"stat": "strength", "difficulty": "normal"}}]}
    pt, ctx, _ = start_w(sealed(door={"id": "door", "ref": "obj.crate", "cell": {"x": 3, "y": 2}}, defs=[crate]))
    assert pt.combat is True
    refuse(pt, ctx, TRAVEL, "combat_in_progress")


# ====================================================================== a check that nobody may try again


PICKDOOR = {**KEYDOOR, "id": "obj.pickdoor", "interactions": [
    {"action": "pick_lock", "from_states": ["locked"], "to_state": "open",
     "check": {"stat": "dexterity", "difficulty": "hard", "tool_group": "grp.picks"}}]}


def _pick_world(*more, defs=()):
    return ring_world([CAGED, {"id": "door", "ref": "obj.pickdoor", "cell": {"x": 3, "y": 2}}, *more], mask=GAP_RING,
                      extra_defs=[PICKDOOR, *defs])


def _turn_of(pt, hid, x=2, y=2):
    pt = pt.model_copy(deep=True)
    c = pt.characters[hid]
    c.pos = c.pos.model_copy(update={"x": x, "y": y})
    pt.turn.side, pt.turn.active, pt.turn.acted, pt.turn.movement_left = "heroes", hid, False, 0
    return pt


def _fail_the_lock(pt, ctx, hid):
    ctx.rng.push(1, 1)
    pt, out = must(_turn_of(pt, hid), ctx, {"type": "interact", "hero": hid, "object": "door", "action": "pick_lock"})
    assert "interact_failed" in [e.kind for e in out.logs]
    return pt


def test_e2_a_lock_every_hero_has_failed_does_not_hold_the_party():
    """D34: a failed check is final for that hero and tool. When nobody is left to try, the door is a wall."""
    pt, ctx, _ = start_w(_pick_world(), heroes=[hero("ann"), hero("bob")])
    assert pt.combat is True
    pt = _fail_the_lock(pt, ctx, "ann")
    assert pt.combat is True                                # bob may still try
    pt = _turn_of(pt, "ann", 1, 2)
    pt = _fail_the_lock(pt, ctx, "bob")
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": pt.turn.active}) if pt.turn.side == "heroes" else (pt, None)
    assert pt.combat is False
    assert pt.scenes["s1"].objects["door"].state == "locked"


def test_e2_a_tool_within_reach_is_one_more_try():
    picks = {"id": "picks", "ref": "tool.picks", "cell": {"x": 1, "y": 3}}
    pt, ctx, _ = start_w(_pick_world(picks))
    pt = _fail_the_lock(pt, ctx, "ann")
    assert pt.combat is True                                # the lockpicks on the floor have not been tried
    pt = _turn_of(pt, "ann", 1, 2)
    pt, _ = must(pt, ctx, {"type": "take_item", "hero": "ann", "object": "picks"})
    pt = _fail_the_lock(pt, ctx, "ann")
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"}) if pt.turn.side == "heroes" else (pt, None)
    assert pt.combat is False


def test_e2_the_second_tool_in_the_pack_is_a_new_try():
    """«It needs another way, tool or hero» — and the hero who carries another tool was still refused, because only
    the first tool of the pack was looked at."""
    crowbar = [{"id": "tool.wire", "kind": "tool", "name": "Bent wire", "bonus": 1},
               {"id": "grp.picks", "kind": "group", "name": "Picks", "purpose": "tool", "members": ["tool.picks", "tool.wire"]}]
    pt, ctx, _ = start_w(_pick_world(defs=crowbar))
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory += ["tool.picks", "tool.wire"]
    pt = _fail_the_lock(pt, ctx, "ann")
    option = next(o for o in interaction_options(_turn_of(pt, "ann"), ctx, "ann", "door") if o["action"] == "pick_lock")
    assert option["available"] is True, option
    pt = _fail_the_lock(pt, ctx, "ann")
    door = pt.scenes["s1"].objects["door"]
    assert sorted(door.attempts) == ["0:tool.picks", "0:tool.wire"]
    refuse(_turn_of(pt, "ann"), ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "pick_lock"},
           "already_tried")


# ====================================================================== the editor


def _issues(v):
    return [(i.level, i.code, i.ref) for i in validate_campaign(v.campaign, v.maps, build_catalog(v))
            if i.code.startswith("enemy_out_of_reach")]


def test_e2_validator_warns_about_an_optional_foe_and_refuses_a_required_one():
    assert _issues(sealed()) == [("warning", "enemy_out_of_reach", "caged")]
    got = _issues(sealed(defs=[KILL], campaign_quests=[{"quest": "q.kill"}]))
    assert ("error", "enemy_out_of_reach_required", "caged") in got, got


@pytest.mark.parametrize("name", ["floor", "open_chest", "key_in_another_scene", "reward"])
def test_e2_validator_accepts_a_key_the_campaign_really_gives(name):
    quests = [{"quest": "q.kill"}]
    if name == "floor":
        v = sealed({"id": "key", "ref": "key.iron", "cell": {"x": 1, "y": 3}}, defs=[KILL], campaign_quests=quests)
    elif name == "open_chest":
        v = sealed(chest={**CHEST, "state": "open"}, defs=[KILL], campaign_quests=quests)
    elif name == "reward":
        gift = {"id": "q.gift", "kind": "quest", "name": "Gift", "activation": "initial", "optional": True,
                "objective": {"type": "visit", "area": "s1", "count": 1}, "rewards": [{"op": "give_item", "item": "key.brass"}]}
        v = sealed(defs=[KILL, gift], campaign_quests=[*quests, {"quest": "q.gift"}])
    else:
        v = sealed(defs=[KILL], campaign_quests=quests)
        far = v.campaign.scenes[1].model_copy(deep=True)
        pl = v.campaign.scenes[0].placements[0].model_copy(update={"id": "brass", "ref": "key.brass"})
        pl = pl.model_copy(update={"cell": pl.cell.model_copy(update={"x": 2, "y": 2})})
        far = far.model_copy(update={"placements": [pl]})
        v = v.model_copy(update={"campaign": v.campaign.model_copy(update={"scenes": [v.campaign.scenes[0], far]})})
    assert _issues(v) == [], name
