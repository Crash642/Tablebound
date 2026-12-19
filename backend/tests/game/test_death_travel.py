"""G11 (death, lenient revive, defeat) + scene transitions, pause gate, victory, traps."""

from app.game import effects as fx
from app.game.engine import Actor

from .factory import hero, kinds, make_version, ok, rejected, start_game, tx_of

BRUTE = [{"id": "b", "ref": "en.brute", "cell": {"x": 2, "y": 3}}]   # adjacent to ann (1,2), not to bob (1,1)



def prop(pt) -> dict:
    """Audit-2 P2: a transition answer names the proposal it answers."""
    return {"proposal": pt.pause.data["proposal"]} if pt.pause is not None and pt.pause.kind == "transition" else {}

def kill(pt, ctx, cid):
    tx = tx_of(pt, ctx)
    fx.kill(tx, tx.pt.characters[cid], None)
    return tx.pt


# ---------------------------------------------------------------- G11 permadeath

def test_g11_permadeath_one_hero_dies_party_continues():
    pt, ctx = start_game(make_version(BRUTE), [hero("ann"), hero("bob")])
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].hp = 1
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    ctx.rng.push(1, 6, 6)         # brute: category draw, then a hitting attack check
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "bob"})
    death = next(e for e in out.logs if e.kind == "death")
    assert death.data["target"] == "ann" and death.data["permanent"] is True
    assert not pt.characters["ann"].alive and pt.outcome is None
    assert pt.turn.active == "bob" and pt.turn.round == 2          # ann is skipped
    rejected(pt, ctx, {"type": "revive", "hero": "bob", "target": "ann"}, "permadeath")
    rejected(pt, ctx.as_actor(Actor.player("ann")), {"type": "end_turn", "hero": "ann"}, "dead")


def test_g11_all_heroes_dead_is_explicit_defeat():
    pt, ctx = start_game(make_version(), [hero("ann"), hero("bob")], mode="test")
    pt, _ = ok(pt, ctx, {"type": "debug_set_hp", "character": "bob", "hp": 0})
    assert pt.outcome is None and pt.turn.active == "ann"
    pt, out = ok(pt, ctx, {"type": "debug_set_hp", "character": "ann", "hp": 0})
    assert pt.outcome == "defeat" and "outcome" in kinds(out)
    rejected(pt, ctx, {"type": "end_turn", "hero": "ann"}, "game_over")


def test_debug_commands_only_in_editor_test():
    pt, ctx = start_game(make_version(), [hero("ann")])
    rejected(pt, ctx, {"type": "debug_set_hp", "character": "ann", "hp": 0}, "forbidden")


# ---------------------------------------------------------------- G11 lenient revive

ALTAR = [{"id": "altar", "ref": "obj.altar", "cell": {"x": 2, "y": 0}}]


def lenient():
    pt, ctx = start_game(make_version(ALTAR), [hero("ann"), hero("bob")], death_mode="lenient")
    assert pt.characters["ann"].revive_left == ctx.ruleset.death.revive_attempts_lenient == 1
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    return kill(pt, ctx, "ann"), ctx


def test_g11_lenient_revive_needs_prepared_condition_and_check():
    pt, ctx = lenient()
    rejected(pt, ctx, {"type": "revive", "hero": "bob", "target": "ann"}, "revive_unavailable")
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "bob", "object": "altar", "action": "use"})
    assert pt.flags["revive_ready"] and pt.turn.active == "bob"
    ctx.rng.push(6, 6)
    pt, out = ok(pt, ctx, {"type": "revive", "hero": "bob", "target": "ann"})
    ann = pt.characters["ann"]
    assert ann.alive and ann.hp == ctx.ruleset.death.revive_hp and ann.revive_left == 0
    assert kinds(out).count("turn_ended") == 1 and pt.turn.active == "ann"   # revived ann plays next round
    rejected(pt, ctx, {"type": "revive", "hero": "bob", "target": "ann"}, "not_your_turn")
    # second death: the individual limit is spent
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt = kill(pt, ctx, "ann")
    # 0.3.0 rework U11: the altar's one-time ops are spent — the server says so instead of a silent no-op
    rejected(pt, ctx, {"type": "interact", "hero": "bob", "object": "altar", "action": "use"}, "already_done")
    rejected(pt, ctx, {"type": "revive", "hero": "bob", "target": "ann"}, "no_revives_left")


def test_g11_failed_revive_spends_the_attempt_and_the_condition_once():
    pt, ctx = lenient()
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "bob", "object": "altar", "action": "use"})
    ctx.rng.push(1, 1)
    pt, out = ok(pt, ctx, {"type": "revive", "hero": "bob", "target": "ann"})
    assert "revive_failed" in kinds(out)
    assert not pt.characters["ann"].alive and pt.characters["ann"].revive_left == 0
    assert pt.flags["revive_ready"] is False
    assert pt.turn.active == "bob" and pt.turn.round == 2     # ann is dead: bob again


def test_g11_physical_revive_is_one_pending_check():
    pt, ctx = start_game(make_version(ALTAR), [hero("ann"), hero("bob")], death_mode="lenient",
                         dice_mode="physical")
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt = kill(pt, ctx, "ann")
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "bob", "object": "altar", "action": "use"})
    pt, _ = ok(pt, ctx, {"type": "revive", "hero": "bob", "target": "ann"})
    cid = pt.pending.id
    pt, _ = ok(pt, ctx, {"type": "roll", "hero": "bob", "check_id": cid, "faces": [6, 5]})
    rejected(pt, ctx, {"type": "roll", "hero": "bob", "check_id": cid, "faces": [6, 5]}, "stale_check")
    assert pt.characters["ann"].alive and pt.characters["ann"].revive_left == 0


# ---------------------------------------------------------------- travel / pause / victory

from .world_factory import gather  # noqa: E402

VAULT = {"id": "map.vault", "name": "Vault", "grid": {"cols": 4, "rows": 4, "cell_px": 64},
         "blocked": ["....", "....", "....", "...."],
         "points": [{"id": "in", "kind": "entry", "cell": {"x": 0, "y": 0}}]}


def two_scenes(outcome=None):
    scenes = [
        {"id": "s1", "map_id": "map.hall", "map_version": 1, "name": "Hall",
         "placements": [{"id": "chest", "ref": "obj.chest", "cell": {"x": 8, "y": 1}, "contents": ["pot.heal"]}]},
        {"id": "s2", "map_id": "map.vault", "map_version": 1, "name": "Vault", **({"outcome": outcome} if outcome else {}),
         "role": "terminal" if outcome else "free"},
    ]
    return make_version(scenes=scenes, maps={"map.vault@1": VAULT},
                        transitions=[{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2",
                                      "to_point": "in"}])


def walk_to_exit(pt, ctx, heroes):
    """Debug-free walk: ann reaches (8,2) next to the exit (9,2) over two turns."""
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    for h in heroes:
        pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": h})
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 8, "y": 2})
    return pt


def test_travel_solo_and_return_keeps_scene_instance_state():
    pt, ctx = start_game(two_scenes(), [hero("ann")])
    rejected(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"}, "too_far")
    pt = walk_to_exit(pt, ctx, ["ann"])
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "chest", "action": "open"})
    pt, _ = ok(pt, ctx, {"type": "take_item", "hero": "ann", "object": "chest"})
    pt, out = ok(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"})
    assert pt.scene == "s2" and pt.characters["ann"].pos.cell() == (0, 0) and pt.turn.active == "ann"
    assert pt.turn.movement_left == 0 and "turn_ended" not in kinds(out)
    pt, _ = ok(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"})      # two-way back
    assert pt.scene == "s1" and pt.characters["ann"].pos.cell() == (9, 2)      # arrives at the exit point
    assert pt.scenes["s1"].objects["chest"].looted
    rejected(pt, ctx, {"type": "take_item", "hero": "ann", "object": "chest"}, "empty")   # no second loot


def test_travel_no_gm_needs_everyones_ack_and_pause_blocks_play():
    # §1.2 (owner, stabilization): pressing the exit is the initiator's own consent; every other living hero at
    # the exit answers for itself, then the whole group moves once.
    pt, ctx = start_game(two_scenes(), [hero("ann"), hero("bob")], mode="no_gm")
    pt = gather(walk_to_exit(pt, ctx, ["ann", "bob"]), ctx, "t1")
    pt, out = ok(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"})
    assert pt.pause.kind == "transition" and pt.pause.awaiting == ["bob"] and pt.scene == "s1"
    assert pt.pause.data["consented"] == ["ann"]
    rejected(pt, ctx, {"type": "move", "hero": "ann", "x": 7, "y": 2}, "paused")
    rejected(pt, ctx, {"type": "end_turn", "hero": "ann"}, "paused")
    rejected(pt, ctx.as_actor(Actor.player("ann")), {**prop(pt), "type": "ack", "hero": "bob"}, "forbidden")
    rejected(pt, ctx.as_actor(Actor.player("ann")), {**prop(pt), "type": "ack", "hero": "ann"}, "not_awaited")  # no double vote
    assert pt.scene == "s1"
    pt, _ = ok(pt, ctx.as_actor(Actor.player("bob")), {**prop(pt), "type": "ack", "hero": "bob"})
    assert pt.scene == "s2" and pt.pause is None
    assert {pt.characters[h].pos.scene for h in ("ann", "bob")} == {"s2"}


def test_travel_declined_and_gm_does_not_vote_for_players():
    pt, ctx = start_game(two_scenes(), [hero("ann"), hero("bob")], mode="gm")
    pt = gather(walk_to_exit(pt, ctx, ["ann", "bob"]), ctx, "t1")
    pt, _ = ok(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"})
    assert pt.pause.awaiting == ["bob"]
    rejected(pt, ctx.as_actor(Actor("gm")), {**prop(pt), "type": "ack"}, "forbidden")            # GM never agrees for bob
    pt, _ = ok(pt, ctx.as_actor(Actor("gm")), {**prop(pt), "type": "ack", "accept": False})      # but may withdraw it
    assert pt.pause is None and pt.scene == "s1"
    pt, _ = ok(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"})
    pt, _ = ok(pt, ctx.as_actor(Actor.player("bob")), {**prop(pt), "type": "ack", "hero": "bob", "accept": False})
    assert pt.pause is None and pt.scene == "s1"                                     # refusal: nothing moved
    pt, _ = ok(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"})
    pt, _ = ok(pt, ctx.as_actor(Actor.player("bob")), {**prop(pt), "type": "ack", "hero": "bob"})
    assert pt.scene == "s2"


def test_terminal_scene_outcome_victory():
    pt, ctx = start_game(two_scenes(outcome="victory"), [hero("ann")])
    pt = walk_to_exit(pt, ctx, ["ann"])
    pt, out = ok(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"})
    assert pt.outcome == "victory"
    rejected(pt, ctx, {"type": "end_turn", "hero": "ann"}, "game_over")


def test_cannot_leave_during_combat():
    scenes = two_scenes().campaign.model_dump(mode="json")["scenes"]
    scenes[0]["placements"].append({"id": "g", "ref": "en.statue", "cell": {"x": 9, "y": 0}})
    v = make_version(scenes=scenes, maps={"map.vault@1": VAULT},
                     transitions=[{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2",
                                   "to_point": "in"}])
    pt, ctx = start_game(v, [hero("ann")])
    pt = walk_to_exit(pt, ctx, ["ann"])
    assert pt.combat
    rejected(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"}, "combat_in_progress")


# ---------------------------------------------------------------- traps stop movement

def test_hidden_trap_stops_movement_on_its_cell():
    v = make_version([{"id": "trap", "ref": "obj.trap", "cell": {"x": 3, "y": 2}, "hidden": True}])
    pt, ctx = start_game(v, [hero("ann"), hero("bob")])
    hp = pt.characters["ann"].hp
    ctx.rng.push(1, 1)       # passive detection (system roll) fails
    pt, out = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    assert pt.characters["ann"].pos.cell() == (3, 2) and pt.characters["ann"].hp == hp - 2
    moved = next(e for e in out.logs if e.kind == "moved")
    assert moved.data["stopped"] == "trap" and pt.turn.movement_left == 0
    assert pt.turn.active == "ann"                           # no end_turn op: the turn continues
    assert pt.scenes["s1"].objects["trap"].state == "triggered"


def test_detected_trap_stops_before_it_and_can_be_disarmed():
    v = make_version([{"id": "trap", "ref": "obj.trap", "cell": {"x": 3, "y": 2}, "hidden": True}])
    sharp = {"strength": 2, "dexterity": 2, "intellect": 1, "endurance": 1, "perception": 3, "luck": 1}
    pt, ctx = start_game(v, [hero("ann", base_stats=sharp)])
    ctx.rng.push(6, 6)       # 12 + perception 3 = heroic 15
    pt, out = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    assert pt.characters["ann"].pos.cell() == (2, 2) and not pt.scenes["s1"].objects["trap"].hidden
    assert next(e for e in out.logs if e.kind == "trap_detect").audience == "hero:ann"
    ctx.rng.push(6, 6)
    pt, out = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "trap", "action": "disarm"})
    assert pt.scenes["s1"].objects["trap"].state == "disarmed" and kinds(out).count("turn_ended") == 1


def test_trap_with_end_turn_op_interrupts_turn_once():
    trap = {"id": "obj.snare", "kind": "world_object", "name": "Snare", "subtype": "trap",
            "states": ["armed", "triggered"], "initial_state": "armed",
            "trap": [{"op": "end_turn"}]}
    v = make_version([{"id": "snare", "ref": "obj.snare", "cell": {"x": 2, "y": 2}, "hidden": True}],
                     extra_defs=[trap])
    pt, ctx = start_game(v, [hero("ann"), hero("bob")])
    pt, out = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 4, "y": 2})
    assert pt.characters["ann"].pos.cell() == (2, 2)
    assert kinds(out).count("turn_ended") == 1 and pt.turn.active == "bob"


def test_known_trap_is_avoided_by_the_path_when_possible():
    v = make_version([{"id": "trap", "ref": "obj.trap", "cell": {"x": 2, "y": 2}}])
    pt, ctx = start_game(v, [hero("ann")])
    hp = pt.characters["ann"].hp
    pt, out = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    path = next(e for e in out.logs if e.kind == "moved").data["path"]
    assert [2, 2] not in path and pt.characters["ann"].hp == hp
