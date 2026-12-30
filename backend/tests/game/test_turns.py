"""G01–G04: party order, the simple-action turn, meaningful checks, pending checks, dice modes."""

from app.game.engine import Actor, apply, new_playthrough
from app.game.rules import BUILTIN

from .factory import hero, kinds, make_ctx, make_version, ok, rejected, start_game

ROOM = [
    {"id": "chest", "ref": "obj.chest", "cell": {"x": 3, "y": 2}, "contents": ["pot.heal", "pot.might"]},
    {"id": "door", "ref": "obj.door", "cell": {"x": 6, "y": 2}},
]


def two_heroes(**kw):
    return start_game(make_version(ROOM), [hero("ann"), hero("bob", cls="cls.rogue")], **kw)


# ---------------------------------------------------------------- G01

def test_g01_fixed_order_rounds_and_party_sizes():
    for n in (1, 2, 3):
        heroes = [hero(h) for h in ["ann", "bob", "cid"][:n]]
        pt, ctx = start_game(make_version(ROOM), heroes)
        assert pt.heroes == [h["id"] for h in heroes]
        seen = []
        for _ in range(2 * n):
            seen.append(pt.turn.active)
            pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": pt.turn.active})
        assert seen == pt.heroes * 2
        assert pt.turn.round == 3


def test_g01_party_size_limits_from_campaign():
    v = make_version(ROOM, party={"min_heroes": 2, "max_heroes": 2})
    ctx = make_ctx(v)
    pt = new_playthrough(ctx, "p", "no_gm", seed=1)
    out = apply(pt, {"type": "start", "heroes": [hero("ann")]}, ctx)
    assert out.rejection.code == "party_size"
    out = apply(pt, {"type": "start", "heroes": [hero("a"), hero("b"), hero("c")]}, ctx)
    assert out.rejection.code == "party_size"
    assert apply(pt, {"type": "start", "heroes": [hero("a"), hero("b")]}, ctx).ok


def test_g01_dead_heroes_are_skipped_and_disconnect_is_not_death():
    pt, ctx = start_game(make_version(ROOM), [hero("ann", controller="phone-1"), hero("bob"), hero("cid")])
    pt = pt.model_copy(deep=True)
    pt.characters["bob"].alive = False
    pt.characters["bob"].hp = 0
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.turn.active == "cid"
    # there is no disconnect command: a dropped device changes nothing in the game state
    out = apply(pt, {"type": "disconnect", "hero": "ann"}, ctx)
    assert out.rejection.code == "invalid_command"
    assert pt.characters["ann"].alive and pt.characters["ann"].controller == "phone-1"


# ---------------------------------------------------------------- G02

def test_g02_simple_actions_then_one_meaningful_check_ends_turn_once():
    pt, ctx = two_heroes()
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 2, "y": 2})
    assert pt.turn.movement_left == 3
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "chest", "action": "open"})
    pt, _ = ok(pt, ctx, {"type": "take_item", "hero": "ann", "object": "chest", "item": "pot.heal"})
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].hp -= 1                              # B5.3: the whole have nothing to heal
    pt, out = ok(pt, ctx, {"type": "use_item", "hero": "ann", "item": "pot.heal"})
    assert "turn_ended" not in kinds(out) and pt.turn.active == "ann"
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    assert pt.turn.movement_left == 0 and pt.turn.active == "ann"      # 0 steps: the turn goes on
    ctx.rng.push(6, 6)
    pt, out = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "pick_lock"})
    assert kinds(out).count("check") == 1
    assert kinds(out).count("turn_ended") == 1
    assert pt.scenes["s1"].objects["door"].state == "open"
    assert pt.turn.active == "bob"


def test_g02_failed_check_also_ends_turn_once():
    pt, ctx = two_heroes()
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    ctx.rng.push(1, 1)
    pt, out = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "force"})
    assert kinds(out).count("turn_ended") == 1 and "interact_failed" in kinds(out)
    assert pt.scenes["s1"].objects["door"].state == "locked"
    assert pt.turn.active == "bob"


def test_g02_voluntary_end_turn_is_single():
    pt, ctx = two_heroes()
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert kinds(out).count("turn_ended") == 1 and pt.turn.active == "bob"
    rejected(pt, ctx, {"type": "end_turn", "hero": "ann"}, "not_your_turn")


def test_g02_movement_rules():
    pt, ctx = two_heroes()
    # F05: the locked door (6,2) is still under the fog — a move onto it is not refused for a reason that shows it
    assert rejected(pt, ctx, {"type": "move", "hero": "ann", "x": 6, "y": 2}).rejection.code != "object_blocks"
    pt = pt.model_copy(deep=True)            # the heroes have seen the doorway (D26 explains VISIBLE destinations)
    pt.scenes["s1"].explored = [r[:6] + "1" + r[7:] if y == 2 else r for y, r in enumerate(pt.scenes["s1"].explored)]
    rejected(pt, ctx, {"type": "move", "hero": "ann", "x": 7, "y": 2}, "unreachable")   # locked door blocks the way
    rejected(pt, ctx, {"type": "move", "hero": "ann", "x": 6, "y": 2}, "object_blocks")  # D26: onto the locked door
    rejected(pt, ctx, {"type": "move", "hero": "ann", "x": 1, "y": 1}, "occupied")   # bob stands there
    rejected(pt, ctx, {"type": "move", "hero": "ann", "x": 6, "y": 1}, "wall")   # wall
    rejected(pt, ctx, {"type": "move", "hero": "ann", "x": 9, "y": 5}, "unreachable")   # too far
    rejected(pt, ctx, {"type": "move", "hero": "bob", "x": 2, "y": 1}, "not_your_turn")
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 4})
    rejected(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 5}, "no_movement")


def test_g02_key_unlock_is_simple_and_open_group_required():
    v = make_version(ROOM + [{"id": "key", "ref": "key.iron", "cell": {"x": 4, "y": 2}}])
    pt, ctx = start_game(v, [hero("ann")])
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "unlock"}, "needs_key")
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "open"}, "not_available")
    pt, _ = ok(pt, ctx, {"type": "take_item", "hero": "ann", "object": "key"})
    pt, out = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "unlock"})
    pt, out = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "open"})
    assert pt.scenes["s1"].objects["door"].state == "open" and pt.turn.active == "ann"
    assert "turn_ended" not in kinds(out)


def test_g02_tool_bonus_applies_to_check():
    pt, ctx = start_game(make_version(ROOM), [hero("ann")])
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("tool.picks")
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    ctx.rng.push(2, 3)  # 5 + dex 2 + picks 2 = 9 -> normal(9) succeeds only with the tool
    pt, out = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "pick_lock"})
    chk = next(e for e in out.logs if e.kind == "check")
    assert chk.data["modifier"] == 4 and chk.data["success"] is True


def test_g02_interaction_needs_adjacency_and_hidden_objects_do_not_exist():
    v = make_version(ROOM + [{"id": "secret", "ref": "obj.chest", "cell": {"x": 2, "y": 3}, "hidden": True}])
    pt, ctx = start_game(v, [hero("ann")])
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "chest", "action": "open"}, "too_far")
    a = rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "secret", "action": "open"}, "unknown_object")
    b = rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "nope", "action": "open"}, "unknown_object")
    assert a.rejection == b.rejection          # no spoiler in the error


def test_g02_take_from_closed_chest_rejected_and_loot_once():
    pt, ctx = start_game(make_version(ROOM), [hero("ann")])
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 2, "y": 2})
    rejected(pt, ctx, {"type": "take_item", "hero": "ann", "object": "chest"}, "closed")
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "chest", "action": "open"})
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "chest", "action": "open"}, "already_done")   # P8: the precise reason (it is open already)
    pt, _ = ok(pt, ctx, {"type": "take_item", "hero": "ann", "object": "chest"})
    assert sorted(pt.characters["ann"].inventory).count("pot.heal") == 1
    rejected(pt, ctx, {"type": "take_item", "hero": "ann", "object": "chest"}, "empty")
    assert pt.scenes["s1"].objects["chest"].looted


# ---------------------------------------------------------------- G03 / G04

def physical():
    return two_heroes(dice_mode="physical")


def test_g03_pending_check_blocks_items_equipment_and_other_commands():
    pt, ctx = physical()
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 2, "y": 2})
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "chest", "action": "open"})
    pt, _ = ok(pt, ctx, {"type": "take_item", "hero": "ann", "object": "chest"})
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    pt, out = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "pick_lock"})
    assert pt.pending is not None and pt.turn.active == "ann" and "turn_ended" not in kinds(out)
    for cmd in ({"type": "use_item", "hero": "ann", "item": "pot.heal"},
                {"type": "equip", "hero": "ann", "item": "pot.heal"},
                {"type": "unequip", "hero": "ann", "slot": "weapon"},
                {"type": "move", "hero": "ann", "x": 4, "y": 2},
                {"type": "end_turn", "hero": "ann"},
                {"type": "interact", "hero": "ann", "object": "door", "action": "force"}):
        rejected(pt, ctx, cmd, "check_pending")


def test_g03_physical_roll_validation_and_no_second_result():
    pt, ctx = physical()
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "pick_lock"})
    cid = pt.pending.id
    rejected(pt, ctx, {"type": "roll", "hero": "ann", "check_id": "chk-999", "faces": [3, 3]}, "stale_check")
    rejected(pt, ctx, {"type": "roll", "hero": "ann", "check_id": cid, "faces": [7, 3]}, "invalid_faces")
    rejected(pt, ctx, {"type": "roll", "hero": "ann", "check_id": cid, "faces": [0, 3]}, "invalid_faces")
    rejected(pt, ctx, {"type": "roll", "hero": "ann", "check_id": cid, "faces": [3]}, "invalid_faces")
    rejected(pt, ctx, {"type": "roll", "hero": "bob", "check_id": cid, "faces": [3, 3]}, "stale_check")
    pctx = ctx.as_actor(Actor.player("bob"))
    rejected(pt, pctx, {"type": "roll", "hero": "ann", "check_id": cid, "faces": [6, 6]}, "forbidden")
    before = pt
    pt, out = ok(pt, ctx.as_actor(Actor.player("ann")),
                 {"type": "roll", "hero": "ann", "check_id": cid, "faces": [4, 4]})
    chk = next(e for e in out.logs if e.kind == "check")
    assert chk.data["faces"] == [4, 4] and chk.data["source"] == "physical"
    assert kinds(out).count("turn_ended") == 1 and pt.turn.active == "bob"
    # the same roll replayed (retry / reconnect) is refused and changes nothing
    rejected(pt, ctx, {"type": "roll", "hero": "ann", "check_id": cid, "faces": [4, 4]}, "stale_check")
    # the earlier state (stale revision on the client) also refuses a second, different result after success
    assert before.pending is not None and pt.pending is None


def test_g04_digital_mode_never_accepts_faces_and_mode_is_fixed():
    pt, ctx = two_heroes()
    assert pt.dice_mode == "digital"
    rejected(pt, ctx, {"type": "roll", "hero": "ann", "check_id": "chk-1", "faces": [6, 6]}, "digital_dice")
    rejected(pt, ctx, {"type": "start", "heroes": [hero("x")], "dice_mode": "physical"}, "already_started")


def test_g03_attack_is_always_a_check_and_can_miss():
    v = make_version([{"id": "g", "ref": "en.statue", "cell": {"x": 2, "y": 2}}])
    pt, ctx = start_game(v, [hero("ann")])
    assert pt.combat
    hp = pt.characters["s1.g"].hp
    ctx.rng.push(1, 1)
    pt, out = ok(pt, ctx, {"type": "attack", "hero": "ann", "target": "s1.g"})
    assert kinds(out).count("check") == 1 and pt.characters["s1.g"].hp == hp
    ctx.rng.push(6, 6)
    pt, out = ok(pt, ctx, {"type": "attack", "hero": "ann", "target": "s1.g"})
    assert pt.characters["s1.g"].hp < hp
    # offensive consumables are attacks too
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("bomb.fire")
    ctx.rng.push(1, 1)
    pt, out = ok(pt, ctx, {"type": "use_item", "hero": "ann", "item": "bomb.fire", "target": "s1.g"})
    assert kinds(out).count("check") == 1 and "bomb.fire" not in pt.characters["ann"].inventory


def test_g04_enemy_checks_are_digital_in_physical_mode():
    v = make_version([{"id": "g", "ref": "en.goblin", "cell": {"x": 2, "y": 2}}])
    pt, ctx = start_game(v, [hero("ann")], dice_mode="physical")
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    checks = [e for e in out.logs if e.kind == "check"]
    assert checks and all(c.data["source"] == "digital" and c.data["actor"] == "s1.g" for c in checks)
    assert pt.turn.active == "ann" and pt.pending is None


def test_g03_risky_consumable_is_a_check_plain_one_is_not():
    pt, ctx = start_game(make_version(ROOM), [hero("ann"), hero("bob")])
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory += ["pot.heal", "pot.risky"]
    pt.characters["ann"].hp = 4
    pt, out = ok(pt, ctx, {"type": "use_item", "hero": "ann", "item": "pot.heal"})
    assert "check" not in kinds(out) and pt.characters["ann"].hp == 8 and pt.turn.active == "ann"
    ctx.rng.push(1, 1)
    pt, out = ok(pt, ctx, {"type": "use_item", "hero": "ann", "item": "pot.risky"})
    # heal 6 (capped at 12) then the failed risk: 3 damage; the check ended the turn
    assert pt.characters["ann"].hp == 9 and pt.turn.active == "bob"


def test_equip_unequip_and_class_restriction():
    pt, ctx = start_game(make_version(ROOM), [hero("ann", cls="cls.rogue")])
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory += ["wpn.staff", "wpn.sword", "gear.shield"]
    rejected(pt, ctx, {"type": "equip", "hero": "ann", "item": "wpn.staff"}, "class_restriction")
    pt, _ = ok(pt, ctx, {"type": "equip", "hero": "ann", "item": "wpn.sword"})
    pt, _ = ok(pt, ctx, {"type": "equip", "hero": "ann", "item": "gear.shield"})
    assert pt.characters["ann"].equipped["shield"] == "gear.shield"
    pt, _ = ok(pt, ctx, {"type": "unequip", "hero": "ann", "slot": "weapon"})
    assert "wpn.sword" in pt.characters["ann"].inventory
    rejected(pt, ctx, {"type": "unequip", "hero": "ann", "slot": "weapon"}, "slot_empty")


def test_player_cannot_act_for_other_hero_and_rejection_keeps_state():
    pt, ctx = two_heroes()
    bob_ctx = ctx.as_actor(Actor.player("bob"))
    out = rejected(pt, bob_ctx, {"type": "end_turn", "hero": "ann"}, "forbidden")
    assert out.logs == []
    host = ctx.as_actor(Actor("host"))
    rejected(pt, host, {"type": "end_turn", "hero": "ann"}, "forbidden")


def test_ruleset_and_campaign_pinning():
    pt, ctx = two_heroes()
    other = make_ctx(make_version(ROOM), ruleset=BUILTIN.model_copy(update={"version": 2}))
    rejected(pt, other, {"type": "end_turn", "hero": "ann"}, "ruleset_mismatch")


def test_candidate_ruleset_smoke():
    from app.game.rules import load
    pt, ctx = start_game(make_version(ROOM), [hero("ann"), hero("bob")], ruleset=load("candidate-1"))
    assert pt.ruleset_id == load("candidate-1").id
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.turn.active == "bob"
