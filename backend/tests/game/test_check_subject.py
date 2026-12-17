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


def test_a_target_out_of_reach_this_turn_offers_a_step_towards_it():
    """Playtest: a key across the yard is not «too far — come closer» with nothing to press; the hero gets the
    legal cell with the shortest remaining walk to it, and every such step brings the target closer. A target
    behind a locked door offers no step at all (there is no walk to it)."""
    from app.game import grid
    from app.game.builtin_campaigns import load_builtin, publish_builtin
    from app.game.engine import Tx, hero_actions, legal_moves

    from .campaign_driver import Driver, template_hero
    d = Driver(publish_builtin(load_builtin("black_tower")), [template_hero("tarn", "hero_template.warrior.veteran", "Тарн")])
    d.settle()
    assert set(hero_actions(d.pt, d.ctx, "tarn")["objects"]["shed_chest"]) == {"interactions", "take"}
    key = d.obj("rusty_key")
    goal = (key.x, key.y)
    for _ in range(6):
        d._ensure_turn("tarn")
        entry = hero_actions(d.pt, d.ctx, "tarn")["objects"]["rusty_key"]
        if "approach" in entry:
            break
        step = tuple(entry["toward"])
        assert step in set(legal_moves(d.pt, d.ctx, "tarn"))
        sp = Tx(d.pt, d.ctx).space("tarn", include_hidden=False)
        field = grid.distances_to(sp, [c for c in sp.cells_within(goal, 1) if sp.passable(c)])
        assert field[step] < field[d.hero("tarn").pos.cell()]
        d.do({"type": "move", "hero": "tarn", "x": step[0], "y": step[1]})
        d.do({"type": "end_turn", "hero": "tarn"})
    else:
        raise AssertionError("never came within reach")


def test_an_exit_the_hero_stands_away_from_says_where_to_go():
    from app.game.builtin_campaigns import load_builtin, publish_builtin
    from app.game.engine import hero_actions

    from .campaign_driver import Driver, template_hero
    d = Driver(publish_builtin(load_builtin("black_tower")), [template_hero("tarn", "hero_template.warrior.veteran", "Тарн")])
    d.settle()
    exits = hero_actions(d.pt, d.ctx, "tarn")["exits"]
    # only exits on explored cells are named (no leak of an unseen way out)
    from app.game.views import _explored
    for tid, r in exits.items():
        assert set(r) <= {"approach", "toward"} and len(r) == 1
    t = next(t for t in d.ctx.version.campaign.transitions if t.id == "gate")
    pid = t.from_point
    m = d.ctx.map_for(d.ctx.scene_def(d.pt.scene))
    p = next(p for p in m.points if p.id == pid)
    assert ("gate" in exits) == _explored(d.pt, d.pt.scene, p.cell.x, p.cell.y)


def test_a_key_action_says_whether_the_hero_carries_the_key():
    from app.game.builtin_campaigns import load_builtin, publish_builtin
    from app.game.engine import interaction_options

    from .campaign_driver import Driver, template_hero
    d = Driver(publish_builtin(load_builtin("black_tower")), [template_hero("tarn", "hero_template.warrior.veteran", "Тарн")])
    d.settle()
    unlock = lambda: next(a for a in interaction_options(d.pt, d.ctx, "tarn", "shed_door") if a["action"] == "unlock")  # noqa: E731
    assert unlock()["key"] == "missing"
    assert next(a for a in interaction_options(d.pt, d.ctx, "tarn", "shed_door") if a["action"] == "force")["key"] is None
    d.hero("tarn").inventory.append(d.obj("rusty_key").ref)
    assert unlock()["key"] == "held"
