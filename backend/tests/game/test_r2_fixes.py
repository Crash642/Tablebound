"""Engine defects found by the R2 real-engine series (tools/balance/engine_sim)."""

from app.game import effects as fx
from app.game.engine import legal_moves

from .factory import enemy, hero, kinds, make_version, ok, start_game


def test_moving_into_an_unseen_occupant_bumps_and_reveals_instead_of_rejecting():
    v = make_version([{"id": "amb", "ref": "en.statue", "cell": {"x": 3, "y": 2}, "hidden": True}])
    pt, ctx = start_game(v, [hero("ann")])
    assert [3, 2] in [list(c) for c in legal_moves(pt, ctx, "ann")]     # shown as free: no leak
    pt, out = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 4, "y": 2})
    moved = next(e for e in out.logs if e.kind == "moved")
    assert moved.data["stopped"] == "blocked" and "bumped" in kinds(out)
    assert pt.characters["ann"].pos.cell() == (2, 2) and not pt.characters["s1.amb"].hidden
    assert pt.combat                                                    # the ambusher is now seen


def test_movement_floor_holds_after_gear_penalties():
    tower = {"id": "gear.tower", "kind": "gear", "name": "Tower", "slot": "shield", "defense": 2, "movement_mod": -3}
    v = make_version(extra_defs=[tower])
    pt, ctx = start_game(v, [hero("ann")])
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("gear.tower")
    pt, _ = ok(pt, ctx, {"type": "equip", "hero": "ann", "item": "gear.tower"})
    assert fx.movement(ctx, pt.characters["ann"]) == ctx.ruleset.derived.movement.min


def test_enemy_support_on_ally_in_fog_never_blocks_the_hero_command():
    mend = {"id": "ab.mend", "kind": "ability", "name": "Mend", "target": "ally", "range": 8,
            "ops": [{"op": "heal", "amount": 2, "target": "ally"}]}
    healer = enemy("en.healer", "support", {"support": 1}, attacks=[], abilities=["ab.mend"])
    v = make_version([{"id": "h", "ref": "en.healer", "cell": {"x": 4, "y": 2}},
                      {"id": "w", "ref": "en.goblin", "cell": {"x": 9, "y": 5}}], extra_defs=[mend, healer])
    pt, ctx = start_game(v, [hero("ann")])
    pt = pt.model_copy(deep=True)
    pt.characters["s1.w"].hp = 1                       # wounded ally standing in unexplored fog
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.turn.active == "ann" and pt.characters["s1.w"].hp == 3
