"""Stabilization D03-D06, D39: one model for validation, publication and start; pinned rules identity."""

from __future__ import annotations

import pytest

from app.game import rules as rules_mod
from app.game.catalog import Condition
from app.game.engine import Actor, apply, build_context, new_playthrough
from app.game.publish import PublishRefused, publish_campaign, version_hash
from app.game.rules import BUILTIN, RulesetIntegrityError
from app.game.validate import has_errors, validate_campaign
from app.game.world import CampaignVersion

from .maps_factory import campaign, cat, codes, maps_of, pl, scene, terminal_room, tr, two_rooms


K = two_rooms()[1]


def _two_scene(placements=(), *, outcome="victory", role="terminal", condition=None):
    m, k = two_rooms()
    v = terminal_room()
    t = tr("t1", "hall", "exit", "vault", "entry", two_way=False, **({"condition": condition} if condition else {}))
    c = campaign([scene("hall", m, list(placements)), scene("vault", v, role=role, outcome=outcome)], [t])
    return c, maps_of(m, v), k


def _start(cv: CampaignVersion):
    ctx = build_context(cv, Actor("system"))
    pt = new_playthrough(ctx, "pt", "solo", seed=3)
    return apply(pt, {"type": "start", "heroes": [{"id": "ann", "name": "Ann", "class_id": "class.scout",
                                                   "base_stats": {"strength": 2, "dexterity": 2, "intellect": 2,
                                                                  "endurance": 2, "perception": 1, "luck": 1}}]}, ctx)


def test_d03_a_class_cannot_be_placed_and_publication_refuses_it_with_an_address():
    c, maps, k = _two_scene([pl("bad", "class.warden", K["q"])])
    iss = validate_campaign(c, maps, cat())
    bad = [i for i in iss if i.code == "placement_kind"]
    assert bad and bad[0].level == "error" and bad[0].scene == "hall" and bad[0].ref == "bad"
    with pytest.raises(PublishRefused):
        publish_campaign(c, maps, cat())


def test_d03_a_supported_object_publishes_and_starts():
    c, maps, k = _two_scene([pl("key1", "key.red", K["q"])])
    cv = publish_campaign(c, maps, cat())
    out = _start(cv)
    assert out.ok, out.rejection


def test_d04_an_impossible_stat_requirement_on_the_only_exit_blocks_publication():
    c, maps, _ = _two_scene(condition=Condition(stat_at_least={"strength": 999999}))
    iss = validate_campaign(c, maps, cat())
    assert "no_terminal_reachable" in codes(iss, "error")
    with pytest.raises(PublishRefused):
        publish_campaign(c, maps, cat())


def test_d04_a_reachable_stat_requirement_is_not_a_blocking_error():
    c, maps, _ = _two_scene(condition=Condition(stat_at_least={"strength": 2}))
    iss = validate_campaign(c, maps, cat())
    assert "no_terminal_reachable" not in codes(iss, "error")


def test_d05_terminal_without_outcome_is_refused_neutral_is_an_explicit_end():
    c, maps, _ = _two_scene(outcome=None)
    assert "terminal_without_outcome" in codes(validate_campaign(c, maps, cat()), "error")
    with pytest.raises(PublishRefused):
        publish_campaign(c, maps, cat())
    c2, maps2, _ = _two_scene(outcome="neutral")
    cv = publish_campaign(c2, maps2, cat())
    out = _start(cv)
    assert out.ok
    pt = out.state
    ctx = build_context(cv, Actor("system"))
    from app.game.engine import Tx, _enter_scene
    tx = Tx(pt.model_copy(deep=True), ctx)
    _enter_scene(tx, "vault", None)
    assert tx.pt.outcome == "neutral"


def test_d06_rules_numbers_are_part_of_the_version_and_a_playthrough_keeps_its_own():
    c, maps, _ = _two_scene()
    rs_a = BUILTIN
    rs_b = BUILTIN.model_copy(update={"derived": BUILTIN.derived.model_copy(
        update={"hp": BUILTIN.derived.hp.model_copy(update={"base": BUILTIN.derived.hp.base + 4})})})
    assert (rs_a.id, rs_a.version) == (rs_b.id, rs_b.version)
    cv_a = publish_campaign(c, maps, cat(), ruleset=rs_a)
    cv_b = publish_campaign(c, maps, cat(), ruleset=rs_b)
    assert cv_a.content_hash != cv_b.content_hash and cv_a.ruleset_hash != cv_b.ruleset_hash
    assert version_hash(cv_a) == cv_a.content_hash
    hp_a = _start(cv_a).state.characters["ann"].max_hp
    hp_b = _start(cv_b).state.characters["ann"].max_hp
    assert hp_b == hp_a + 4
    # a playthrough started on A refuses to run with B's numbers (same id/version) instead of silently switching
    pt = _start(cv_a).state
    ctx_b = build_context(cv_a, Actor("system"), ruleset=rs_b)
    out = apply(pt, {"type": "end_turn", "hero": "ann"}, ctx_b)
    assert not out.ok and out.rejection.code == "ruleset_mismatch"
    # a tampered snapshot is refused when the context is built (load/resume)
    bad = cv_a.model_copy(deep=True)
    bad.ruleset_snapshot["derived"]["hp"]["base"] += 1
    with pytest.raises(RulesetIntegrityError):
        build_context(bad, Actor("system"))
    # the version plays with its snapshot, not with whatever the build ships under that id
    assert build_context(cv_b, Actor("system")).ruleset.derived.hp.base == rs_b.derived.hp.base


def test_d39_missing_ruleset_file_is_an_error_not_other_numbers(monkeypatch, tmp_path):
    rules_mod.load.cache_clear()
    real = rules_mod.DATA_DIR
    monkeypatch.setattr(rules_mod, "DATA_DIR", tmp_path)
    try:
        with pytest.raises(KeyError):
            rules_mod.load("candidate-1")
    finally:
        monkeypatch.setattr(rules_mod, "DATA_DIR", real)
        rules_mod.load.cache_clear()
    rs = rules_mod.load("candidate-1")
    assert rs.id == "candidate-1" and rs.derived.hp.base == 10       # the shipped file, never builtin (8)


def test_live_nodes_follow_a_failed_check():
    """U32: the node after a failed check is reachable (no false dialogue_node_unreachable)."""
    from types import SimpleNamespace as N
    from app.game.validate import live_nodes
    dd = N(start="a", starts=[], nodes=[N(id="a", options=[N(next="ok", fail_next="angry")]),
                                        N(id="ok", options=[]), N(id="angry", options=[]), N(id="orphan", options=[])])
    assert [n.id for n in live_nodes(dd)] == ["a", "ok", "angry"]
    dd.starts = [N(node="orphan")]                       # 0.3.3: a later visit opens there
    assert [n.id for n in live_nodes(dd)] == ["a", "ok", "angry", "orphan"]
