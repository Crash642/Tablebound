"""Follow-up batch: generalist free points, trap saves, enemies on traps, validator-aligned interaction rules."""

from app.game.dice import CounterRng

from .factory import enemy, hero, kinds, make_version, ok, rejected, start_game, STATS_OK
from app.game.engine import apply, new_playthrough
from .factory import make_ctx

JACK = {"id": "cls.jack", "kind": "class", "name": "Jack", "free_points": 2, "stat_mods": {"strength": 1}}


def _start(v, spec):
    ctx = make_ctx(v)
    pt = new_playthrough(ctx, "p", "solo", seed=1)
    return apply(pt, {"type": "start", "heroes": [spec]}, ctx)


def test_generalist_free_points_validated():
    v = make_version(extra_defs=[JACK])
    out = _start(v, hero("ann", cls="cls.jack", bonus={"luck": 2}))
    assert out.ok and out.state.characters["ann"].base_stats["luck"] == STATS_OK["luck"] + 2
    assert _start(v, hero("ann", cls="cls.jack", bonus={"luck": 3})).rejection.code == "invalid_hero"
    assert _start(v, hero("ann", cls="cls.jack", bonus={"luck": -1})).rejection.code == "invalid_hero"
    assert _start(v, hero("ann", bonus={"luck": 1})).rejection.code == "invalid_hero"          # fighter: 0 points
    strong = dict(STATS_OK, strength=4, dexterity=0)
    out = _start(v, hero("ann", cls="cls.jack", base_stats=strong, bonus={"strength": 2}))    # 4+1+2 > max 6
    assert out.rejection.code == "invalid_hero"


SAVE_TRAP = {"id": "obj.pit", "kind": "world_object", "name": "Pit", "subtype": "trap",
             "states": ["armed", "triggered"], "initial_state": "armed",
             "trap": [{"op": "damage", "amount": 3, "target": "enemy"}],
             "trap_save": {"stat": "luck", "difficulty": "normal"}}


def test_trap_save_success_avoids_harm_without_spending_turn():
    v = make_version([{"id": "pit", "ref": "obj.pit", "cell": {"x": 2, "y": 2}, "hidden": True}],
                     extra_defs=[SAVE_TRAP])
    pt, ctx = start_game(v, [hero("ann"), hero("bob")])
    hp = pt.characters["ann"].hp
    ctx.rng.push(6, 6)
    pt, out = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 4, "y": 2})
    save = next(e for e in out.logs if e.kind == "trap_save")
    assert save.data["success"] and save.data["stat"] == "luck"
    assert pt.characters["ann"].hp == hp and pt.characters["ann"].pos.cell() == (2, 2)
    assert pt.turn.active == "ann" and pt.turn.movement_left == 0
    pt2, ctx2 = start_game(v, [hero("ann")])
    ctx2.rng.push(1, 1)
    pt2, _ = ok(pt2, ctx2, {"type": "move", "hero": "ann", "x": 4, "y": 2})
    assert pt2.characters["ann"].hp == hp - 3


CORRIDOR = ["##########", "##########", "..........", "##########", "##########", "##########"]


def test_enemy_triggers_hidden_trap_and_stops_on_it():
    runner = enemy("en.runner", "aggressive", {"advance": 1})
    v = make_version([{"id": "r", "ref": "en.runner", "cell": {"x": 5, "y": 2}},
                      {"id": "t", "ref": "obj.trap", "cell": {"x": 4, "y": 2}, "hidden": True}],
                     extra_defs=[runner], mask=CORRIDOR)
    pt, ctx = start_game(v, [hero("ann")], rng=CounterRng())
    assert pt.combat
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    r = pt.characters["s1.r"]
    assert r.pos.cell() == (4, 2) and r.hp == r.max_hp - 2
    assert pt.scenes["s1"].objects["t"].state == "triggered" and "trap_triggered" in kinds(out)
    assert pt.turn.active == "ann"


GOLD = [{"id": "key.gold", "kind": "item", "name": "Gold key"},
        {"id": "grp.gold", "kind": "group", "name": "Gold keys", "purpose": "open", "members": ["key.gold"]}]


def test_placement_open_group_overrides_unlock_open_groups_only():
    v = make_version([{"id": "door", "ref": "obj.door", "cell": {"x": 2, "y": 2}, "open_group": "grp.gold"},
                      {"id": "chest", "ref": "obj.chest", "cell": {"x": 2, "y": 1}, "open_group": "grp.gold",
                       "contents": ["pot.heal"]}], extra_defs=GOLD)
    pt, ctx = start_game(v, [hero("ann")])
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("key.iron")
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "unlock"}, "needs_key")
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "chest", "action": "open"}, "needs_key")
    pt.characters["ann"].inventory.append("key.gold")
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "unlock"})
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "open"})  # ungrouped: no key needed
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "chest", "action": "open"})
    assert pt.scenes["s1"].objects["door"].state == "open"


LEVER = {"id": "obj.lever", "kind": "world_object", "name": "Lever", "subtype": "mechanism",
         "interactions": [{"action": "pull", "ops": [{"op": "give_item", "item": "pot.heal"}]}]}
PILE = {"id": "obj.pile", "kind": "world_object", "name": "Rubble", "subtype": "container",
        "interactions": [{"action": "search"}, {"action": "take"}]}
CRATE = {"id": "obj.crate", "kind": "world_object", "name": "Crate", "subtype": "container"}


def test_interaction_ops_granted_once_and_container_access_rules():
    v = make_version([{"id": "lever", "ref": "obj.lever", "cell": {"x": 2, "y": 2}},
                      {"id": "pile", "ref": "obj.pile", "cell": {"x": 2, "y": 1}, "contents": ["key.iron"]},
                      {"id": "pile2", "ref": "obj.pile", "cell": {"x": 1, "y": 3}, "contents": ["pot.might", "pot.heal"]},
                      {"id": "crate", "ref": "obj.crate", "cell": {"x": 0, "y": 2}, "contents": ["pot.swift"]}],
                     extra_defs=[LEVER, PILE, CRATE])
    pt, ctx = start_game(v, [hero("ann")])
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "lever", "action": "pull"})
    # 0.3.0 rework U11: an action that changes no state is done once per object — the repeat is refused by the
    # server (not merely granted nothing), so the reward can never come twice and the player is told it is spent
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "lever", "action": "pull"}, "already_done")
    assert pt.characters["ann"].inventory.count("pot.heal") == 1
    rejected(pt, ctx, {"type": "take_item", "hero": "ann", "object": "pile"}, "closed")
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "pile", "action": "search"})
    pt, _ = ok(pt, ctx, {"type": "take_item", "hero": "ann", "object": "pile"})
    pt, _ = ok(pt, ctx, {"type": "take_item", "hero": "ann", "object": "crate"})        # no open/search gate
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "pile2", "action": "take"})
    inv = pt.characters["ann"].inventory
    assert {"key.iron", "pot.swift", "pot.might"} <= set(inv) and pt.scenes["s1"].objects["pile2"].looted
