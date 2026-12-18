"""«Ярмарочная арена» (V4): combat plus a local event pool (corpus groups) and a global pool (own events) of
different categories; one and two heroes; victory through a quest-gated gate, defeat by death."""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import load_builtin, publish_builtin, validate_builtin

from .campaign_driver import WORLD, Driver, template_hero

pytestmark = pytest.mark.skipif(not WORLD, reason="needs the WORLD systems (events / quests)")

VET, MEDIC, WEAK = "hero_template.warrior.veteran", "hero_template.healer.field_medic", "hero_template.rogue.pickpocket"
GATE = (18, 1)


@pytest.fixture(scope="module")
def version():
    return publish_builtin(load_builtin("arena_events"))


def run(version, heroes, mode, seed):
    d = Driver(version, heroes, mode=mode, seed=seed)
    d.goto(heroes[0]["id"], (9, 7))
    d.fight()
    if not d.over:
        d.travel(heroes[0]["id"], "winners_gate", GATE)
    return d


def test_validates_and_resolves_both_pools(version):
    b = load_builtin("arena_events")
    assert not [i for i in validate_builtin(b) if i.level == "error"]
    assert publish_builtin(b).content_hash == version.content_hash
    cat = {d: version.defs[d] for d in version.defs}
    local = version.campaign.scenes[0].event_pool.events
    glob = version.campaign.global_events.events
    assert len(local) == 4 and all(e.startswith("event.") for e in local)
    assert sorted(glob) == ["ar.event.crowd_cheers", "ar.event.herald", "ar.event.thrown_turnip"]
    cats = lambda ids: {cat[e]["category"] for e in ids}
    assert cats(local) == {"positive", "neutral"} and cats(glob) == {"positive", "negative", "story"}


def test_gate_stays_closed_while_fighters_stand(version):
    d = Driver(version, [template_hero("a", VET)], seed=1)
    assert d.pt.quests["ar.quest.trial"]["status"] == "active"
    out = d.try_act("a", {"type": "travel", "hero": "a", "transition": "winners_gate"})
    assert not out.ok and d.pt.scene == "arena"


# seeds where the dice let a lone veteran through (a fight is dice: other seeds lose); re-picked when the universal
# event pools lost the legacy quest-giving strangers (§131), which changed what the arena pool rolls
@pytest.mark.parametrize("seed", [2, 5, 6, 7, 10])
def test_one_hero_victory_with_events(version, seed):
    d = run(version, [template_hero("a", VET)], "solo", seed)
    assert d.pt.outcome == "victory" and d.pt.scene == "podium"
    assert d.pt.quests["ar.quest.trial"]["status"] == "done"
    assert d.logged("event_check", pool="scene:arena")
    assert d.logged("event")


def test_two_heroes_victory_and_both_pools_fire(version):
    heroes = [template_hero("a", VET), template_hero("b", MEDIC)]
    fired = set()
    for seed in (1, 2, 3, 4, 5, 6):
        d = run(version, heroes, "no_gm", seed)
        assert d.pt.outcome == "victory"
        fired |= {e.data["event"] for e in d.logged("event")}
    assert fired & set(version.campaign.global_events.events)
    assert fired & set(version.campaign.scenes[0].event_pool.events)


def test_victory_is_not_guaranteed(version):
    assert run(version, [template_hero("a", VET)], "solo", 4).pt.outcome == "defeat"
    for seed in (1, 2, 3):
        d = run(version, [template_hero("a", WEAK)], "solo", seed)
        assert d.pt.outcome == "defeat" and d.logged("outcome", outcome="defeat", reason="all_heroes_dead")


def test_same_seed_same_story(version):
    a = run(version, [template_hero("a", VET)], "solo", 5)
    b = run(version, [template_hero("a", VET)], "solo", 5)
    assert [(e.kind, e.data) for e in a.logs] == [(e.kind, e.data) for e in b.logs]
