"""Engine defects found by the R2 real-engine balance series (simulated play on the real engine)."""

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


def test_hero_killed_by_a_round_started_listener_ends_in_defeat_not_internal_error():
    from app.game.engine import build_context, new_playthrough, apply
    from .factory import BUILTIN, SYSTEM, ScriptedRng

    def installer(h):
        def hazard(tx, **_):
            for ch in tx.pt.hero_chars():
                fx.kill(tx, ch, None)
        h.on("round_started", hazard)

    ctx = build_context(make_version(), SYSTEM, rng=ScriptedRng(), ruleset=BUILTIN, installers=[installer])
    pt = apply(new_playthrough(ctx, "p", "solo", seed=1), {"type": "start", "heroes": [hero("ann")]}, ctx).state
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.outcome == "defeat" and "outcome" in kinds(out)


def test_retreat_is_a_disengage_and_a_ranged_enemy_may_shoot_after_it():
    skirm = enemy("en.skirm", "cautious", {"retreat": 1, "attack": 0.001}, hp=20,
                  attacks=[{"name": "sling", "stat": "dexterity", "range": 6, "damage": 1, "accuracy": 4}])

    def enemy_turn(x):
        v = make_version([{"id": "k", "ref": "en.skirm", "cell": {"x": x, "y": 2}}], extra_defs=[skirm])
        pt, ctx = start_game(v, [hero("ann")])
        pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
        return pt, out, next(e for e in out.logs if e.kind == "enemy_decision")

    _, _, far = enemy_turn(4)                    # hero enters at (1, 2)
    assert "retreat" not in far.data["legal"]                  # not threatened: no kiting away
    pt, out, near = enemy_turn(2)
    assert near.data["chosen"] == "retreat"
    k = pt.characters["s1.k"]
    assert max(abs(k.pos.x - 1), abs(k.pos.y - 2)) > 1                          # disengaged
    assert any(e.kind == "attack" and e.data.get("target") == "ann" for e in out.logs)   # and shot from range


def test_total_harm_tie_goes_to_the_higher_potency():
    from app.game.rules import BUILTIN

    from .factory import tx_of
    rs = BUILTIN.model_copy(update={"statuses": BUILTIN.statuses.model_copy(update={"debuff_replace": "total_harm"})})
    pt, ctx = start_game(make_version(), [hero("ann")], ruleset=rs)
    tx = tx_of(pt, ctx)
    ann = tx.pt.characters["ann"]
    assert fx.apply_effect(tx, ann, "fx.poison_weak_long", None)      # 1 x 6 = 6
    assert fx.apply_effect(tx, ann, "fx.poison", None)                # 2 x 3 = 6, potency 2 > 1 -> replaces
    assert not fx.apply_effect(tx, ann, "fx.poison_weak_long", None)  # and the weaker one never comes back
    assert ann.debuffs["poison"].ref == "fx.poison"
