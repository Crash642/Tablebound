"""Playtest of «Чёрная башня»: where to go for a far target (approach / toward, exits) and whether a key is at hand
— the server decides, the panel only offers it.

F05: only what the hero can see is offered. The far targets of these tests start under the fog, so each test first
checks they are NOT offered, then lets the hero see their cell (``_see``) — the approach/toward logic is then tested
on a visible far target, as a player meets it."""


def _see(d, *cells):
    """The hero has seen these cells (as a look from the yard would show them) — nothing else changes."""
    ss = d.pt.scenes[d.pt.scene]
    rows = [list(r) for r in ss.explored]
    for x, y in cells:
        rows[y][x] = "1"
    ss.explored = ["".join(r) for r in rows]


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
    key, chest = d.obj("rusty_key"), d.obj("shed_chest")
    unseen = hero_actions(d.pt, d.ctx, "tarn")["objects"]
    assert "shed_chest" not in unseen and "rusty_key" not in unseen       # F05: under the fog, nothing is offered
    door, crate = d.obj("shed_door"), d.obj("shed_crate")
    _see(d, (chest.x, chest.y), (key.x, key.y), (door.x, door.y), (crate.x, crate.y))   # the shed and its locked door
    assert set(hero_actions(d.pt, d.ctx, "tarn")["objects"]["shed_chest"]) == {"interactions", "take"}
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
    door = d.obj("shed_door")
    assert interaction_options(d.pt, d.ctx, "tarn", "shed_door") == []      # F05: an unseen door offers nothing
    _see(d, (door.x, door.y))
    unlock = lambda: next(a for a in interaction_options(d.pt, d.ctx, "tarn", "shed_door") if a["action"] == "unlock")  # noqa: E731
    assert unlock()["key"] == "missing"
    assert next(a for a in interaction_options(d.pt, d.ctx, "tarn", "shed_door") if a["action"] == "force")["key"] is None
    d.hero("tarn").inventory.append(d.obj("rusty_key").ref)
    assert unlock()["key"] == "held"
