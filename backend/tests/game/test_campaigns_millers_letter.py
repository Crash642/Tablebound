"""«Письмо мельника» (V3): two maps, a narrative pause independent of the mechanical trigger, a quest given
by an NPC dialogue OR the notice board trigger OR the letter itself, a skippable side quest and a secret motive."""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import load_builtin, publish_builtin, validate_builtin

from .campaign_driver import WORLD, Driver, template_hero

pytestmark = pytest.mark.skipif(not WORLD, reason="needs the WORLD systems (quests / triggers / dialogue)")

VET = "hero_template.warrior.veteran"
MILL_PATH, ROAD, MILL_DOOR = (18, 1), (18, 8), (1, 8)


@pytest.fixture(scope="module")
def version():
    return publish_builtin(load_builtin("millers_letter"))


def test_validates_and_publishes_deterministically(version):
    b = load_builtin("millers_letter")
    issues = validate_builtin(b)
    assert not [i for i in issues if i.level == "error"]
    assert {i.ref for i in issues if i.code == "quest_reachable"} == {"ml.quest.letter", "ml.quest.rats", "ml.quest.purse"}
    assert {i.code for i in issues if i.level == "warning"} == {"geometry_not_verified"}
    assert publish_builtin(b).content_hash == version.content_hash
    village = next(s for s in version.campaign.scenes if s.id == "village")
    assert village.narrative and village.triggers
    assert {n.id for n in village.narrative}.isdisjoint({t.id for t in village.triggers})


def _finish(d: Driver, hid: str) -> None:
    d.travel(hid, "mill_path", MILL_PATH)
    assert d.pt.scene == "mill"
    assert d.interact(hid, "letter", "read")
    assert d.pt.quests["ml.quest.letter"]["status"] == "done"
    d.travel(hid, "mill_path", MILL_DOOR)
    d.travel(hid, "road", ROAD)
    assert d.pt.scene == "end" and d.pt.outcome == "victory"


def test_dialogue_route_with_the_side_quest_declined(version):
    d = Driver(version, [template_hero("ivan", VET, "Иван")], seed=1)
    assert d.logged("narrative", point="intro") and d.pt.pause is not None   # the intro pauses the scene
    d.talk("ivan", "village.wife", ["help", "rats_no"])
    assert d.pt.quests["ml.quest.letter"]["status"] == "active"
    assert "ml.quest.rats" not in d.pt.quests
    # the road out stays closed until the letter is read
    d.goto("ivan", ROAD, near=True)
    out = d.try_act("ivan", {"type": "travel", "hero": "ivan", "transition": "road"})
    assert not out.ok and d.pt.scene == "village"
    _finish(d, "ivan")
    assert all(c.alive for c in d.pt.enemies())                         # the rats were never fought


def test_notice_board_trigger_starts_the_quest_without_any_dialogue(version):
    d = Driver(version, [template_hero("ivan", VET)], seed=2)
    assert "ml.quest.letter" not in d.pt.quests
    d.goto("ivan", (10, 4))
    assert d.logged("trigger_fired", trigger="notice_seen")
    assert d.pt.quests["ml.quest.letter"]["status"] == "active"
    _finish(d, "ivan")


def test_reading_the_letter_first_still_completes_the_story(version):
    d = Driver(version, [template_hero("ivan", VET)], seed=3)
    d.goto("ivan", (17, 8))                                             # never crosses the notice area
    assert "ml.quest.letter" not in d.pt.quests
    _finish(d, "ivan")


def test_side_quest_rats(version):
    wins = 0
    for seed in range(1, 6):
        d = Driver(version, [template_hero("ivan", VET)], seed=seed)
        d.talk("ivan", "village.wife", ["help", "rats_yes"])
        assert d.pt.quests["ml.quest.rats"]["status"] == "active"
        d.travel("ivan", "mill_path", MILL_PATH)
        d.goto("ivan", (14, 5))
        d.fight()
        if d.over:
            assert d.pt.outcome == "defeat"
            continue
        assert d.pt.quests["ml.quest.rats"]["status"] == "done"
        assert d.owns("ivan", "consumable.healing_potion.std")
        wins += 1
    assert wins >= 3


def test_secret_motive_belongs_to_the_first_hero_only(version):
    heroes = [template_hero("ivan", VET, "Иван"), template_hero("lada", "hero_template.healer.field_medic", "Лада")]
    d = Driver(version, heroes, mode="no_gm", seed=4)
    q = d.pt.quests["ml.quest.purse"]
    assert q["secret"] and q["hero"] == "ivan"
    d.travel("ivan", "mill_path", MILL_PATH)
    assert d.interact("ivan", "purse", "take")
    assert d.pt.quests["ml.quest.purse"]["status"] == "done"
    for e in d.logs:
        if e.data.get("quest") == "ml.quest.purse":
            assert e.audience in ("hero:ivan", "gm"), e
