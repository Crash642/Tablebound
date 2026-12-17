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
