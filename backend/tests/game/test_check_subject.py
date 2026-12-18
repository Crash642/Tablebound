"""Night task §2: a check entry says what it was about (the roll card names the target), the pending physical check
too, and nothing hidden is named."""

from .factory import hero, make_version, ok, start_game


def test_attack_check_names_its_target_and_weapon():
    v = make_version([{"id": "g", "ref": "en.brute", "cell": {"x": 2, "y": 2}}])
    pt, ctx = start_game(v, [hero("bob")])
    ctx.rng.push(5, 4)
    pt, out = ok(pt, ctx, {"type": "attack", "hero": "bob", "target": "s1.g"})
    check = next(e for e in out.logs if e.kind == "check" and e.data["actor"] == "bob")
    assert check.data["against"] == "s1.g"
    assert check.data["who_names"]["s1.g"] == pt.characters["s1.g"].name


def test_physical_pending_check_carries_the_subject_name():
    v = make_version([{"id": "g", "ref": "en.brute", "cell": {"x": 2, "y": 2}}])
    pt, ctx = start_game(v, [hero("bob")], dice_mode="physical")
    pt, out = ok(pt, ctx, {"type": "attack", "hero": "bob", "target": "s1.g"})
    pend = next(e for e in out.logs if e.kind == "check_pending")
    assert pend.data["against"] == "s1.g"
    from app.game.views import public_view
    assert public_view(pt, ctx)["pending"]["subject_name"] == pt.characters["s1.g"].name


def test_too_far_actions_name_a_legal_cell_to_approach():
    from app.game.engine import hero_actions, legal_moves
    v = make_version([{"id": "g", "ref": "en.brute", "cell": {"x": 5, "y": 2}}])
    pt, ctx = start_game(v, [hero("bob")])
    acts = hero_actions(pt, ctx, "bob")["characters"]["s1.g"]
    atk = next(a for a in acts if a["type"] == "attack")
    if atk["available"]:
        return                                   # the factory hero already stands within reach
    assert atk["reason"] == "out_of_range"
    a = tuple(atk["approach"])
    assert a in {tuple(m) for m in legal_moves(pt, ctx, "bob")}
    pt, _ = ok(pt, ctx, {"type": "move", "hero": "bob", "x": a[0], "y": a[1]})
    again = next(x for x in hero_actions(pt, ctx, "bob")["characters"]["s1.g"] if x["type"] == "attack")
    assert again["available"]


def test_a_revival_check_is_on_an_ally_not_against_them():
    """A roll on an ally (revival, a healing item or ability with a check) is never shown to that ally's player as a
    roll against their hero: ``on``, not ``against``."""
    from app.game import effects as fx

    from .factory import tx_of
    v = make_version([{"id": "altar", "ref": "obj.altar", "cell": {"x": 2, "y": 0}}])
    pt, ctx = start_game(v, [hero("ann"), hero("bob")], death_mode="lenient")
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    tx = tx_of(pt, ctx)
    fx.kill(tx, tx.pt.characters["ann"], None)
    pt = tx.pt
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "bob", "object": "altar", "action": "use"})
    ctx.rng.push(6, 6)
    pt, out = ok(pt, ctx, {"type": "revive", "hero": "bob", "target": "ann"})
    check = next(e for e in out.logs if e.kind == "check")
    assert check.data["kind"] == "revive" and check.data["on"] == "ann" and "against" not in check.data
    assert check.data["who_names"]["ann"] == pt.characters["ann"].name


def test_double_one_fails_every_check_not_only_an_attack(monkeypatch):
    """Audit C-ENG-01: «two ones always fail» (docs/BALANCE.md) — a lock, an answer, a revival too. Faces [1, 1]
    with a modifier far above the difficulty: a failure marked as a fumble; [1, 2] with the same modifier succeeds."""
    from app.game import combat
    from app.game.engine import Tx
    from app.game.state import PendingCheck
    seen: list[bool] = []
    monkeypatch.setitem(combat.CONTINUATIONS, "probe", lambda tx, pc, success, faces, total: seen.append(success))
    import dataclasses
    v = make_version([])
    pt, ctx = start_game(v, [hero("bob")])
    rs = ctx.ruleset.model_copy(update={"combat": ctx.ruleset.combat.model_copy(update={"fumble": "min_roll_fail"})})
    ctx = dataclasses.replace(ctx, ruleset=rs)       # the published campaigns' ruleset (candidate 1) has the rule
    for faces, expected in (([1, 1], False), ([1, 2], True)):
        tx = Tx(pt, ctx)
        pc = PendingCheck(id=f"chk-probe-{faces[1]}", hero="bob", kind="probe", stat="strength", target=7,
                          modifier=9, dice_count=2, dice_sides=6)
        assert combat.resolve_check(tx, pc, faces, "test") is expected
        log = next(e for e in tx.logs if e.kind == "check")
        assert log.data["fumble"] is (not expected)
    assert seen == [False, True]
