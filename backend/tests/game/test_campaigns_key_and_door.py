"""«Ключ и дверь» (V1): the smallest dependency adventure, its NEGATIVE variant and the real-engine route
take key -> unlock -> loot -> travel -> return -> no second loot -> leave."""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import catalog_for, load_builtin, publish_builtin, validate_builtin
from app.game.fill import fill_campaign
from app.game.publish import PublishRefused, publish_campaign
from app.game.validate import validate_campaign

from .campaign_driver import Driver, template_hero

LODGE_EXIT = (14, 7)
YARD_RETURN = (1, 1)
YARD_WICKET = (8, 4)


@pytest.fixture(scope="module")
def kd():
    return load_builtin("key_and_door")


@pytest.fixture(scope="module")
def version(kd):
    return publish_builtin(kd)


def test_validates_and_proves_the_key_path(kd):
    issues = validate_builtin(kd)
    assert [i for i in issues if i.level == "error"] == []
    ok = {i.code for i in issues if i.level == "ok"}
    assert {"terminal_reachable", "no_soft_lock", "dependency_search"} <= ok
    assert {i.code for i in issues if i.level == "warning"} == {"geometry_not_verified"}   # the no-grid road only


def test_negative_variant_key_behind_its_own_door_is_an_error(kd):
    bad = load_builtin("key_and_door", variant="key_behind_door")
    issues = validate_builtin(bad)
    errs = {(i.code, i.ref) for i in issues if i.level == "error"}
    assert ("key_behind_own_door", "pantry_door") in errs
    with pytest.raises(PublishRefused):
        publish_builtin(bad)
    # blind validation keeps the hidden names out of the message
    blind = [i for i in validate_builtin(bad, blind=True) if i.code == "key_behind_own_door"]
    assert blind and all("Ключ" not in i.message and "kd." not in i.message for i in blind)


def test_publication_is_deterministic_and_fills_the_chest(kd, version):
    assert publish_builtin(kd).content_hash == version.content_hash
    lodge = next(s for s in version.campaign.scenes if s.id == "lodge")
    chest = next(p for p in lodge.placements if p.id == "chest")
    assert len(chest.contents) == 1 and chest.contents[0].startswith("consumable.healing_potion")
    assert set(version.defs) >= {"kd.key.pantry", "kd.door.pantry", "kd.chest.pantry", "kd.fill.pantry"}


def test_reservation_puts_a_missing_key_before_the_door_and_keeps_pinned_objects(kd):
    """Without the authored key the fill reserves one: it lands on the near side of the door, never behind it.
    Campaign-bound keys are never drawn by the fill, so the door is rebound to the corpus lock (rusty key)."""
    cat = catalog_for([kd])
    c = kd.campaign.model_copy(deep=True)
    lodge = c.scenes[0]
    lodge.placements = [p for p in lodge.placements if p.id != "key"]
    lodge.placements = [p.model_copy(update={"open_group": "group.open.old"}) if p.id == "pantry_door" else p
                        for p in lodge.placements]
    lodge.placements = [p.model_copy(update={"pinned": True, "contents": ["consumable.healing_potion.minor"]})
                        if p.id == "chest" else p for p in lodge.placements]
    assert any(i.level == "error" for i in validate_campaign(c, kd.maps, cat))
    for seed in (1, 2, 3, 4, 5):
        res = fill_campaign(c, kd.maps, cat, seed=seed)
        placed = {p.id: p for p in res.campaign.scenes[0].placements}
        keys = [p for p in placed.values() if p.ref == "world_object.key.rusty"]
        assert len(keys) == 1 and keys[0].id.startswith("rk-")
        assert keys[0].cell.x < 7                                        # hallway side of the door at x=7
        assert placed["chest"].contents == ["consumable.healing_potion.minor"]   # pinned contents untouched
        assert not [i for i in validate_campaign(res.campaign, kd.maps, cat) if i.level == "error"]
        again = fill_campaign(c, kd.maps, cat, seed=seed)
        assert again.campaign.model_dump() == res.campaign.model_dump()


def test_route_key_door_travel_return_no_second_loot(version):
    d = Driver(version, [template_hero("ada", "hero_template.warrior.veteran", "Ада")], seed=1)
    # the door does not open without the key
    d.goto("ada", (6, 4))
    out = d.try_act("ada", {"type": "interact", "hero": "ada", "object": "pantry_door", "action": "unlock"})
    assert not out.ok
    assert d.obj("pantry_door").state == "locked"
    for action in ("pick_lock", "force"):
        out = d.try_act("ada", {"type": "interact", "hero": "ada", "object": "pantry_door", "action": action})
        assert not out.ok
    # take the key, unlock, loot the chest
    assert d.interact("ada", "key", "take")
    assert d.owns("ada", "kd.key.pantry")
    assert d.interact("ada", "pantry_door", "unlock")
    assert d.obj("pantry_door").state == "open"
    assert d.interact("ada", "chest", "open")
    loot = list(d.obj("chest").contents)
    d.take("ada", "chest")
    assert all(d.owns("ada", i) for i in loot) and d.obj("chest").looted
    # travel to the yard and come back: the scene keeps its state
    d.travel("ada", "back_door", LODGE_EXIT)
    assert d.pt.scene == "yard"
    d.travel("ada", "back_door", YARD_RETURN)
    assert d.pt.scene == "lodge"
    assert d.obj("pantry_door").state == "open" and d.obj("key").removed
    d.goto("ada", (12, 2), near=True)
    again = d.try_act("ada", {"type": "take_item", "hero": "ada", "object": "chest"})
    assert not again.ok and again.rejection.code == "empty"
    # leave by the wicket: explicit victory
    d.travel("ada", "back_door", LODGE_EXIT)
    d.travel("ada", "wicket", YARD_WICKET)
    assert d.pt.scene == "road" and d.pt.outcome == "victory"


def test_two_heroes_need_both_at_the_exit(version):
    heroes = [template_hero("ada", "hero_template.warrior.veteran"), template_hero("bo", "hero_template.rogue.pickpocket")]
    d = Driver(version, heroes, mode="no_gm", seed=2)
    assert d.interact("bo", "key", "take")
    assert d.interact("bo", "pantry_door", "unlock")
    d.travel("ada", "back_door", LODGE_EXIT)
    assert d.pt.scene == "yard" and d.logged("transition_proposed")
    d.travel("ada", "wicket", YARD_WICKET)
    assert d.pt.outcome == "victory"


def test_a_ready_made_hero_starts_with_its_template_kit_only(version):
    """The template's items are the whole starting kit (the class kit is part of it): no spare copy of the worn
    sword, armour or tool; the class consumables come twice, as the balance was measured."""
    d = Driver(version, [template_hero("ada", "hero_template.warrior.veteran"), template_hero("bo", "hero_template.rogue.pickpocket")],
               mode="no_gm", seed=1)
    ada, bo = d.hero("ada"), d.hero("bo")
    assert ada.equipped["weapon"] == "weapon.sword.base" and ada.equipped["armor"] == "gear.chain.base"
    assert sorted(ada.inventory) == ["consumable.healing_potion.minor"] * 2
    assert bo.equipped["weapon"] == "weapon.dagger.base"
    assert sorted(bo.inventory) == ["tool.lockpick.simple"]
