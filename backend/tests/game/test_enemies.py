"""G09–G10: enemy behaviour profiles over seed series, legality, GM auto/manual switch, spatial combat."""

from collections import Counter

from app.game import enemy_ai
from app.game import effects as fx
from app.game.dice import CounterRng
from app.game.engine import Actor

from .factory import hero, kinds, make_ctx, make_version, ok, rejected, start_game, tx_of


def profile_counts(ref, cell=(2, 2), seeds=400, hp=None):
    v = make_version([{"id": "e", "ref": ref, "cell": {"x": cell[0], "y": cell[1]}}])
    pt, ctx = start_game(v, [hero("ann")], rng=CounterRng())
    pt = pt.model_copy(deep=True)
    e = pt.characters["s1.e"]
    if hp is not None:
        e.hp = hp
    pt.turn.side, pt.turn.active = "enemies", e.id
    pt.turn.movement_left = fx.movement(ctx, e)
    counts, seq = Counter(), []
    for seed in range(seeds):
        p = pt.model_copy(deep=True)
        p.rng_seed = seed
        tx = tx_of(p, ctx)
        acts = enemy_ai.legal_actions(tx, tx.pt.characters[e.id])
        cat = enemy_ai.choose_category(tx, tx.pt.characters[e.id], acts)
        counts[cat] += 1
        seq.append(cat)
    return counts, seq, acts


def test_g09_profiles_produce_different_distributions():
    # adjacent to the hero: attack is legal, so 'hold' is not (research S3) and advance is pointless
    gob, _, acts = profile_counts("en.goblin")
    cow, _, _ = profile_counts("en.coward")
    grd, _, _ = profile_counts("en.guard")
    assert set(acts) == {"attack", "retreat"}
    assert gob["attack"] == 400 and grd["attack"] == 400           # no retreat weight -> always attack
    assert cow["retreat"] / 400 > 0.7 and 0 < cow["attack"] / 400 < 0.3
    # out of reach: aggressive advances, defensive holds, cautious retreats/holds
    gob_far, _, acts_far = profile_counts("en.goblin", cell=(5, 5))
    grd_far, _, _ = profile_counts("en.guard", cell=(5, 5))
    cow_far, _, _ = profile_counts("en.coward", cell=(5, 5))
    assert "hold" in acts_far and "attack" not in acts_far
    assert gob_far["advance"] / 400 > 0.6 and grd_far["hold"] == 400
    assert cow_far["advance"] == 0 and cow_far["retreat"] + cow_far["hold"] == 400


def test_g09_only_legal_actions_are_chosen():
    counts, _, acts = profile_counts("en.coward", cell=(5, 5))   # out of reach: attack is not legal
    assert "attack" not in acts and counts["attack"] == 0
    counts, _, acts = profile_counts("en.goblin", cell=(5, 5))
    assert "advance" in acts and "attack" not in acts and counts["attack"] == 0


def test_g09_low_hp_does_not_change_behaviour():
    _, full, _ = profile_counts("en.goblin")
    _, wounded, _ = profile_counts("en.goblin", hp=1)
    assert full == wounded


def test_g09_no_legal_weighted_action_ends_turn():
    v = make_version([{"id": "s", "ref": "en.statue", "cell": {"x": 2, "y": 2}}])
    pt, ctx = start_game(v, [hero("ann")])
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    dec = next(e for e in out.logs if e.kind == "enemy_decision")
    assert dec.data["chosen"] is None and dec.audience == "gm"
    assert [e.data["character"] for e in out.logs if e.kind == "turn_ended"] == ["ann", "s1.s"]
    assert pt.turn.active == "ann" and pt.turn.round == 2


def test_g09_aggressive_enemy_advances_then_attacks():
    v = make_version([{"id": "e", "ref": "en.goblin", "cell": {"x": 4, "y": 2}}])
    advanced = 0
    for seed in range(20):
        pt, ctx = start_game(v, [hero("ann")], rng=CounterRng(), seed=seed)
        assert pt.combat
        pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
        dec = next(e for e in out.logs if e.kind == "enemy_decision")
        assert {"advance", "hold"} <= set(dec.data["legal"]) and "attack" not in dec.data["legal"]
        if dec.data["chosen"] == "advance":
            advanced += 1
            e = pt.characters["s1.e"]
            assert max(abs(e.pos.x - 1), abs(e.pos.y - 2)) == 1          # now adjacent
            assert any(x.kind == "attack" and x.data["attacker"] == "s1.e" for x in out.logs)
        else:
            assert pt.characters["s1.e"].pos.cell() == (4, 2)
    assert advanced >= 10


# ---------------------------------------------------------------- G10

GOB = [{"id": "g", "ref": "en.goblin", "cell": {"x": 2, "y": 3}}]


def test_g10_gm_switches_whole_side_at_safe_boundary():
    pt, ctx = start_game(make_version(GOB), [hero("ann"), hero("bob")], mode="gm")
    gm = ctx.as_actor(Actor("gm"))
    pt, out = ok(pt, gm, {"type": "gm_set_enemy_control", "mode": "manual"})
    assert pt.enemy_control.mode == "auto" and pt.enemy_control.requested == "manual"
    assert next(e for e in out.logs if e.kind == "enemy_control_requested").audience == "gm"
    pt, _ = ok(pt, gm, {"type": "end_turn", "hero": "ann"})
    pt, out = ok(pt, gm, {"type": "end_turn", "hero": "bob"})
    assert pt.enemy_control.mode == "manual" and pt.turn.active == "s1.g" and pt.turn.side == "enemies"
    rejected(pt, gm, {"type": "end_turn", "hero": "ann"}, "not_your_turn")
    ctx.rng.push(6, 6)
    pt, out = ok(pt, gm, {"type": "enemy_act", "enemy": "s1.g", "action": "attack", "target": "ann"})
    chk = next(e for e in out.logs if e.kind == "check")
    assert chk.data["source"] == "digital" and chk.data["actor"] == "s1.g"
    assert pt.turn.active == "ann"                                   # one check, one turn end
    rejected(pt, gm, {"type": "enemy_act", "enemy": "s1.g", "action": "attack", "target": "ann"}, "not_your_turn")
    # back to auto: applied when the enemy's next turn begins, it then acts by itself
    pt, _ = ok(pt, gm, {"type": "gm_set_enemy_control", "mode": "auto"})
    pt, _ = ok(pt, gm, {"type": "end_turn", "hero": "ann"})
    pt, out = ok(pt, gm, {"type": "end_turn", "hero": "bob"})
    assert pt.enemy_control.mode == "auto" and pt.turn.active == "ann"
    assert any(e.kind == "enemy_decision" for e in out.logs)


def test_g10_manual_enemy_can_move_then_end():
    v = make_version([{"id": "g", "ref": "en.goblin", "cell": {"x": 4, "y": 4}}])
    pt, ctx = start_game(v, [hero("ann")], mode="gm")
    gm = ctx.as_actor(Actor("gm"))
    pt, _ = ok(pt, gm, {"type": "gm_set_enemy_control", "mode": "manual"})
    pt, _ = ok(pt, gm, {"type": "end_turn", "hero": "ann"})
    rejected(pt, gm, {"type": "enemy_act", "enemy": "s1.g", "action": "attack", "target": "ann"}, "out_of_range")
    pt, _ = ok(pt, gm, {"type": "enemy_act", "enemy": "s1.g", "action": "move", "x": 3, "y": 3})
    pt, _ = ok(pt, gm, {"type": "enemy_act", "enemy": "s1.g", "action": "end"})
    assert pt.turn.active == "ann" and pt.characters["s1.g"].pos.cell() == (3, 3)


def test_g10_only_gm_can_switch_or_command_enemies():
    pt, ctx = start_game(make_version(GOB), [hero("ann")], mode="no_gm")
    for actor in (Actor("host"), Actor.player("ann"), Actor("gm")):   # a GM actor in a no-GM game is refused too
        rejected(pt, ctx.as_actor(actor), {"type": "gm_set_enemy_control", "mode": "manual"}, "forbidden")
    pt, ctx = start_game(make_version(GOB), [hero("ann")], mode="gm")
    rejected(pt, ctx.as_actor(Actor.player("ann")), {"type": "gm_set_enemy_control", "mode": "manual"}, "forbidden")
    rejected(pt, ctx.as_actor(Actor("gm")), {"type": "enemy_act", "enemy": "s1.g", "action": "end"}, "auto_control")


def test_g10_spatial_encounter_no_teleport_second_hero_acts_from_own_place():
    v = make_version([{"id": "g", "ref": "en.goblin", "cell": {"x": 8, "y": 4}}])
    pt, ctx = start_game(v, [hero("ann"), hero("bob")], rng=CounterRng())
    assert not pt.combat
    bob_at = pt.characters["bob"].pos.cell()
    pt, out = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    assert pt.combat and "combat_started" in kinds(out)
    moved = next(e for e in out.logs if e.kind == "moved")
    assert moved.data["stopped"] in ("enemy_spotted", None)
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.turn.active == "bob" and pt.characters["bob"].pos.cell() == bob_at   # not pulled into the fight
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "bob", "x": 2, "y": 0})
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "bob"})
    assert any(e.kind in ("enemy_moved", "attack", "enemy_decision") for e in out.logs)   # enemies act after heroes
    assert pt.turn.active == "ann" and pt.turn.round == 2


def test_combat_ends_when_enemies_die_and_order_stays():
    v = make_version([{"id": "g", "ref": "en.statue", "cell": {"x": 2, "y": 2}}])
    pt, ctx = start_game(v, [hero("ann"), hero("bob")])
    pt = pt.model_copy(deep=True)
    pt.characters["s1.g"].hp = 1
    ctx.rng.push(6, 6)
    pt, out = ok(pt, ctx, {"type": "attack", "hero": "ann", "target": "s1.g"})
    assert "combat_ended" in kinds(out) and not pt.combat and pt.turn.active == "bob"
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "bob"})
    assert pt.turn.active == "ann" and pt.turn.side == "heroes"
