"""«Дорога в тумане»: an adventure made only of no-grid scenes (structural checks; no movement on a grid).
The way across the ford is learnt from the hermit OR found with a hard perception check; the bog is a
one-way explicit defeat."""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import load_builtin, publish_builtin, validate_builtin

from .campaign_driver import WORLD, Driver, template_hero

VET = "hero_template.warrior.veteran"


@pytest.fixture(scope="module")
def version():
    return publish_builtin(load_builtin("fog_road"))


def test_no_grid_validation_is_structural_and_clean(version):
    b = load_builtin("fog_road")
    issues = validate_builtin(b)
    assert not [i for i in issues if i.level == "error"]
    assert {i.code for i in issues if i.level == "warning"} == {"geometry_not_verified"}
    assert {"terminal_reachable", "no_soft_lock"} <= {i.code for i in issues if i.level == "ok"}
    assert all(b.maps[k].grid is None for k in b.maps)
    assert publish_builtin(b).content_hash == version.content_hash


def _act(d: Driver, cmd: dict):
    return d.act(cmd["hero"], cmd)


def test_bog_is_an_explicit_defeat(version):
    d = Driver(version, [template_hero("a", VET)], seed=1)
    _act(d, {"type": "travel", "hero": "a", "transition": "road"})
    assert d.pt.scene == "ford"
    _act(d, {"type": "travel", "hero": "a", "transition": "bog_path"})
    assert d.pt.scene == "bog" and d.pt.outcome == "defeat"


def test_ford_is_closed_until_the_way_is_known(version):
    d = Driver(version, [template_hero("a", VET)], seed=2)
    _act(d, {"type": "travel", "hero": "a", "transition": "road"})
    out = d.try_act("a", {"type": "travel", "hero": "a", "transition": "cross"})
    assert not out.ok and d.pt.scene == "ford"
    # back to the crossroads and again: the two-way road keeps working without a grid
    _act(d, {"type": "travel", "hero": "a", "transition": "road"})
    assert d.pt.scene == "crossroads"


@pytest.mark.skipif(not WORLD, reason="dialogue needs the WORLD systems")
def test_hermit_shows_the_ford_victory(version):
    d = Driver(version, [template_hero("a", VET)], seed=3)
    for _ in range(10):
        out = d.try_act("a", {"type": "interact", "hero": "a", "object": "signpost", "action": "read"})
        if any(e.kind == "interacted" for e in out.logs):
            break
    _act(d, {"type": "travel", "hero": "a", "transition": "road"})
    _act(d, {"type": "dialogue_start", "hero": "a", "npc": "ford.hermit"})
    s = d.dialogue()
    d.do({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "show"})
    d.settle()
    if d.dialogue() is not None:
        d.do({"type": "dialogue_leave", "session": d.dialogue()["id"]})
    assert d.pt.flags.get("fr_ford_known")
    _act(d, {"type": "travel", "hero": "a", "transition": "cross"})
    assert d.pt.scene == "hamlet" and d.pt.outcome == "victory"


def test_searching_the_stones_without_help(version):
    """Stabilization D34: the hard search is ONE try per hero under unchanged conditions (no re-roll until success).
    A failure is not a soft-lock: the hermit still shows the ford; a success opens the crossing directly."""
    results = {}
    for seed in range(1, 41):
        d = Driver(version, [template_hero("a", VET)], seed=seed)
        _act(d, {"type": "travel", "hero": "a", "transition": "road"})
        out = d.try_act("a", {"type": "interact", "hero": "a", "object": "stones", "action": "search"})
        found = any(e.kind == "interacted" for e in out.logs)
        if not found:
            again = d.try_act("a", {"type": "interact", "hero": "a", "object": "stones", "action": "search"})
            assert not again.ok and again.rejection.code == "already_tried"
            assert d.obj("stones").state == "unknown"
            _act(d, {"type": "dialogue_start", "hero": "a", "npc": "ford.hermit"})
            s = d.dialogue()
            d.do({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "show"})
            d.settle()
            if d.dialogue() is not None:
                d.do({"type": "dialogue_leave", "session": d.dialogue()["id"]})
        _act(d, {"type": "travel", "hero": "a", "transition": "cross"})
        results[seed] = (found, d.pt.outcome)
    assert all(o == "victory" for _, o in results.values()), results
    assert {f for f, _ in results.values()} == {True, False}, results       # both branches really exercised
