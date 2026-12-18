"""«Чёрная башня» (V7): validation, deterministic publication and scripted routes on the REAL engine.

Routes (tests/game/bt_routes.py): front door + fight (solo and two heroes), sneak through the dry well
and the side gallery, the explicit dark ending (defeat) and a reckless lone hero who dies (defeat).
Outcomes come from the engine's own dice / enemy AI / events with fixed playthrough seeds.
"""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import catalog_for, load_builtin, publish_builtin, validate_builtin
from app.game.catalog import normalize_name
from app.game.publish import PublishRefused, version_hash
from app.game.validate import validate_campaign

from . import bt_routes as R
from .campaign_driver import WORLD, Driver, template_hero


@pytest.fixture(scope="module")
def bt():
    return load_builtin("black_tower")


@pytest.fixture(scope="module")
def version(bt):
    return publish_builtin(bt)


def errors(issues):
    return [i for i in issues if i.level == "error"]


# ------------------------------------------------------------------ structure and validation

def test_structure_matches_the_brief(bt):
    c = bt.campaign
    assert (c.party.min_heroes, c.party.max_heroes) == (1, 2)
    assert set(c.party.modes) == {"gm", "no_gm", "solo"}
    grid_scenes = [s for s in c.scenes if bt.maps[f"{s.map_id}@{s.map_version}"].grid is not None]
    assert 3 <= len(grid_scenes) <= 5
    assert {s.outcome for s in c.scenes if s.role == "terminal"} == {"victory", "defeat"}
    one_way = [t for t in c.transitions if not t.two_way]
    assert any(t.id == "well" for t in one_way)                      # the one-way door
    assert any(t.two_way for t in c.transitions)                     # return paths
    motive = [q for q in c.quests if q.assigned_to == "hero_slot"]
    assert motive and motive[0].hero_slot == 0
    assert c.global_events and any(s.event_pool for s in c.scenes)
    defs = {d["id"]: d for d in bt.defs}
    boss = defs["bt.boss.lens_keeper"]
    assert boss["role"] == "boss" and boss["campaign_bound"] is True and boss["status"] == "supported"
    assert defs["bt.npc.velm"]["campaign_bound"] and defs["bt.dlg.velm"]["universal"] is False
    for s in c.scenes:                                               # narrative and triggers stay independent
        for n in s.narrative:
            assert not any(t.id == n.id for t in s.triggers)


def test_names_are_unique_against_the_corpus(bt):
    cat = catalog_for([bt])                                          # raises on any id / name collision
    names = [normalize_name(d.name) for d in cat.defs.values()]
    assert len(names) == len(set(names))


def test_validates_with_zero_errors_and_keys_before_doors(bt):
    issues = validate_builtin(bt)
    assert errors(issues) == []
    codes = {i.code for i in issues}
    assert "terminal_reachable" in codes
    assert not codes & {"key_behind_own_door", "key_missing", "key_unreachable", "key_in_one_way_branch",
                        "door_never_opens", "soft_lock", "no_terminal_reachable"}
    ok_quests = {i.ref for i in issues if i.code == "quest_reachable"}
    assert ok_quests == {"bt.quest.signal", "bt.quest.gloves", "bt.quest.plans"}


def test_no_technical_lock_exact_search(bt):
    """The hidden trap is the only undecided fact for the analyser; it gates nothing, so with it revealed the
    dependency search is exact and proves that no reachable state loses every ending."""
    from app.game.publish import prepare_for_publication
    cat = catalog_for([bt])
    c, _ = prepare_for_publication(bt.campaign, bt.maps, cat)
    scenes = []
    for s in c.scenes:
        scenes.append(s.model_copy(update={"placements": [p.model_copy(update={"hidden": False}) for p in s.placements]}))
    issues = validate_campaign(c.model_copy(update={"scenes": scenes}), bt.maps, cat)
    codes = {i.code: i.level for i in issues}
    assert codes.get("no_soft_lock") == "ok" and codes.get("dependency_search") == "ok"


def test_publication_is_deterministic(bt, version):
    again = publish_builtin(bt)
    assert again.content_hash == version.content_hash == version_hash(version)
    assert errors(version.issues) == []
    assert "bt.boss.lens_keeper" in version.defs and "bt.map.yard@1" in version.maps
    # the resolved fill is pinned: the shed crate got concrete contents, pools are concrete lists
    yard = next(s for s in version.campaign.scenes if s.id == "yard")
    crate = next(p for p in yard.placements if p.id == "shed_crate")
    assert crate.contents and yard.event_pool.events
    assert version.campaign.global_events.events


def test_breaking_the_only_ending_is_refused(bt):
    """Negative control: removing the stairs crank AND the climb alternative makes the beacon unreachable."""
    cat = catalog_for([bt])
    stairs = cat.defs["bt.obstacle.stairs"].model_copy(update={"interactions": cat.defs["bt.obstacle.stairs"].interactions[:1]})
    cat.defs["bt.obstacle.stairs"] = stairs
    c = bt.campaign.model_copy(deep=True)
    for s in c.scenes:
        if s.id == "archive":
            s.placements = [p for p in s.placements if p.id not in ("crank", "valve")]
    with pytest.raises(PublishRefused) as e:
        from app.game.publish import publish_campaign
        publish_campaign(c, bt.maps, cat)
    assert any(i.code in ("no_terminal_reachable", "door_never_opens") for i in e.value.issues if i.level == "error")


# ------------------------------------------------------------------ routes on the real engine

def test_victory_route_solo_front_door(version):
    # seed 2: the archive shelf no longer needs a roll once the journal is read (D34), which shifts the dice
    # sequence; seed 1 now ends in a defeat at the keeper (see test_victory_is_not_guaranteed)
    d = R.fight_route(version, seed=2)
    assert d.pt.outcome == "victory" and d.pt.scene == "end_light"
    assert d.logged("trigger_fired", trigger="campfire_cache") or not WORLD
    assert d.pt.flags.get("bt_beacon_lit")
    assert all(not c.alive for c in d.pt.characters.values() if c.id.startswith(("hall.watch", "beacon.keeper")))
    # the hidden trap and the boss were real obstacles, not scenery
    assert d.logged("combat_started") and d.logged("death")
    if WORLD:
        assert d.pt.quests["bt.quest.signal"]["status"] == "done"
    # playtest: the ending's narration is read and closed like any other — the game is over, the pause is not stuck
    assert d.pt.pause is not None and d.pt.pause.kind == "narrative"
    d.do({"type": "ack", "hero": d.pt.pause.awaiting[0], "accept": True})
    assert d.pt.pause is None and d.pt.outcome == "victory"
    assert d.try_({"type": "end_turn", "hero": "tarn"}).rejection.code == "game_over"


def test_victory_is_reproducible_from_the_same_seed(version):
    a, b = R.fight_route(version, seed=3), R.fight_route(version, seed=3)
    assert a.pt.model_dump() == b.pt.model_dump()


def test_two_hero_route_no_gm_and_private_motive(version):
    heroes = [template_hero("tarn", R.STRONG, "Тарн"), template_hero("mira", R.SECOND, "Мира")]
    d = R.fight_route(version, seed=2, heroes=heroes, mode="no_gm")
    assert d.pt.outcome == "victory"
    assert d.logged("transition_proposed")                           # group travel needs every hero's consent
    if WORLD:
        q = d.pt.quests["bt.quest.plans"]
        assert q["secret"] and q["hero"] == "tarn"                    # hero slot 0
        for e in d.logs:
            if e.data.get("quest") == "bt.quest.plans":
                assert e.audience in ("hero:tarn", "gm"), e


def test_sneak_route_never_wakes_the_hall_watch(version):
    d = R.sneak_route(version, seed=4)
    assert d.pt.outcome == "victory"
    assert d.pt.flags.get("mech.green")                               # the lever opened the gallery gate
    watch = [c for c in d.pt.characters.values() if c.id.startswith("hall.watch")]
    assert watch and all(c.alive and not c.engaged for c in watch)
    assert d.logged("transition", transition="well")


def test_one_way_well_has_no_way_back(version):
    d = Driver(version, [template_hero("mira", R.STRONG)], seed=5)
    d.travel("mira", "well", R.YARD_WELL)
    assert d.pt.scene == "archive"
    d.goto("mira", (1, 1))
    out = d.try_act("mira", {"type": "travel", "hero": "mira", "transition": "well"})
    assert not out.ok and out.rejection.code == "unknown_transition"


def test_dark_ending_is_an_explicit_defeat(version):
    d = R.dark_route(version, seed=1)
    assert d.pt.outcome == "defeat" and d.pt.scene == "end_dark"
    assert d.logged("outcome", outcome="defeat", reason="terminal_scene")


def test_light_cannot_be_lit_after_the_oil_is_cut(version):
    d = Driver(version, [template_hero("mira", R.STRONG)], seed=6)
    d.travel("mira", "well", R.YARD_WELL)
    assert d.interact("mira", "valve", "use")
    d.goto("mira", (21, 3))
    out = d.try_act("mira", {"type": "travel", "hero": "mira", "transition": "hatch"})
    assert not out.ok                                                  # not next to the trapdoor: still in the archive
    assert d.pt.flags.get("bt_oil_cut") and not d.pt.flags.get("bt_beacon_lit")


@pytest.mark.parametrize("seed", [3, 4, 6])
def test_reckless_lone_hero_can_die(version, seed):
    d = R.reckless_route(version, seed=seed)
    assert d.pt.outcome == "defeat"
    assert d.logged("outcome", outcome="defeat", reason="all_heroes_dead")


def test_victory_is_not_guaranteed(version):
    """The dice decide: the same sensible front-door plan wins on most seeds and loses on some; the weak lone
    hero who storms the hall loses."""
    outcomes = {s: R.fight_route(version, seed=s).pt.outcome for s in range(1, 21)}
    assert list(outcomes.values()).count("victory") >= 15, outcomes
    assert "defeat" in outcomes.values(), outcomes
    reckless = [R.reckless_route(version, seed=s).pt.outcome for s in range(1, 11)]
    assert reckless.count("defeat") >= 5, reckless


def test_a_fight_written_for_two_is_lighter_for_one_hero(version):
    """Balance §4: the hall watch and the keeper's escort have a line that joins only a party of two (min_heroes);
    a lone hero meets fewer enemies in the real hall, a pair the whole watch."""
    d = Driver(version, [template_hero("a", R.STRONG)], seed=5)
    d.travel("a", "well", R.YARD_WELL)
    d.travel("a", "hatch", R.ARCHIVE_TRAPDOOR)
    assert d.pt.scene == "hall"
    assert sorted(c.ref for c in d.pt.characters.values() if c.id.startswith("hall.watch")) == \
        ["bt.enemy.crossbow", "bt.enemy.sentry"]
    assert sum(m.count for m in d.ctx.catalog.get("bt.enc.hall").members_for(2)) == 3
    lens = d.ctx.catalog.get("bt.enc.lens")
    assert [m.ref for m in lens.members_for(1)] == ["bt.boss.lens_keeper"] and len(lens.members_for(2)) == 2


def test_a_hero_who_died_for_good_does_not_size_the_fight_of_the_survivor(version):
    """Audit C-ENG-02: the encounter is sized by the LIVING heroes — the survivor of a pair meets the watch of one."""
    d = Driver(version, [template_hero("a", R.STRONG), template_hero("b", R.STRONG)], seed=5)
    d.pt.characters["b"].alive, d.pt.characters["b"].hp = False, 0      # fell for good (permadeath)
    assert d.pt.party_size() == 1
    d.travel("a", "well", R.YARD_WELL)
    d.travel("a", "hatch", R.ARCHIVE_TRAPDOOR)
    assert d.pt.scene == "hall"
    assert sorted(c.ref for c in d.pt.characters.values() if c.id.startswith("hall.watch")) == \
        ["bt.enemy.crossbow", "bt.enemy.sentry"]


def test_an_encounter_always_has_someone_for_a_lone_hero():
    from pydantic import ValidationError

    from app.game.catalog import EncounterDef
    base = {"id": "enc.x", "kind": "encounter", "name": "X", "origin": "builtin"}
    ok = EncounterDef.model_validate({**base, "members": [{"ref": "en.a", "count": 1}, {"ref": "en.b", "count": 2, "min_heroes": 3}]})
    assert [m.ref for m in ok.members_for(1)] == ["en.a"] and [m.ref for m in ok.members_for(3)] == ["en.a", "en.b"]
    with pytest.raises(ValidationError):
        EncounterDef.model_validate({**base, "members": [{"ref": "en.b", "count": 2, "min_heroes": 2}]})


@pytest.mark.skipif(not WORLD, reason="dialogue needs the WORLD systems")
def test_a_conversation_check_names_the_partner(version):
    """Night task §2: the roll card of a check made in a conversation names who the hero talks to."""
    d = Driver(version, [template_hero("mira", R.STRONG)], seed=7)
    npc = next(c for c in d.pt.characters if c.endswith("raven"))
    d.goto("mira", d.pt.characters[npc].pos.cell(), near=True)
    d.act("mira", {"type": "dialogue_start", "hero": "mira", "npc": npc})
    s = d.dialogue()
    out = d.do({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "look"})
    check = next(e for e in out.logs if e.kind == "check")
    assert check.data["kind"] == "dialogue" and check.data["npc"] == npc
    assert check.data["npc_name"] == d.pt.characters[npc].name


@pytest.mark.skipif(not WORLD, reason="dialogue needs the WORLD systems")
def test_keeper_dialogue_starts_quest_and_side_quest_is_skippable(version):
    d = Driver(version, [template_hero("mira", R.STRONG)], seed=7)
    d.travel("mira", "well", R.YARD_WELL)
    d.talk("mira", "archive.velm", ["signal", "back", "niche"])
    assert d.pt.quests["bt.quest.signal"]["status"] == "active"
    assert d.pt.quests["bt.quest.gloves"]["status"] == "active"
    # the side quest: drain the niche, open the crate, take the gloves -> reward exactly once
    assert d.interact("mira", "drain_valve", "use", retries=20)
    assert d.interact("mira", "flooded", "use")
    assert d.interact("mira", "niche_crate", "open")
    d.take("mira", "niche_crate")
    assert d.pt.quests["bt.quest.gloves"]["status"] == "done"
    assert d.owns("mira", "consumable.healing_potion.std")
    again = d.try_act("mira", {"type": "take_item", "hero": "mira", "object": "niche_crate"})
    assert not again.ok and again.rejection.code == "empty"
    # skipping it entirely is fine too: the sneak route wins without ever starting it
    s = R.sneak_route(version, seed=4)
    assert s.pt.outcome == "victory" and "bt.quest.gloves" not in s.pt.quests
