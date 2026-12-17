"""Scripted routes through «Чёрная башня» on the real engine (used by test_campaigns_black_tower.py).

Each route is a plain sequence of player decisions; the engine decides everything else (dice, enemy AI,
events, triggers). A route returns the driver so the test can inspect the final state and the log.
"""

from __future__ import annotations

from app.game.world import CampaignVersion

from .campaign_driver import Driver, Stuck, template_hero

# map cells (see content/campaigns/black_tower/maps)
YARD_GATE_IN = (18, 1)
YARD_WELL = (17, 8)
HALL_TRAPDOOR = (1, 9)
HALL_STAIRS = (25, 1)
HALL_GALLERY_OPENING = (4, 7)
HALL_LANDING = (25, 4)
ARCHIVE_TRAPDOOR = (24, 8)
ARCHIVE_DARK_EXIT = (14, 8)
BEACON_ROOF = (7, 1)

STRONG = "hero_template.warrior.veteran"
SECOND = "hero_template.healer.field_medic"
WEAK = "hero_template.rogue.pickpocket"


def _archive_loot(d: Driver, h: str, *, lever: bool) -> None:
    """Crank from the desk, star chart from the shelf, the keeper's journal (starts the main quest)."""
    if lever:
        assert d.interact(h, "lever", "pull")
    assert d.interact(h, "crank", "take")
    d.interact(h, "journal", "read")       # the keeper's journal starts the quest and tells where the chart lies
    assert d.interact(h, "shelf_chart", "search")   # known place: no roll needed (finite attempts, D34)
    d.take(h, "shelf_chart")
    assert d.owns(h, "bt.item.star_chart") and d.owns(h, "bt.item.crank")


def _top(d: Driver, h: str) -> None:
    """From the hall landing: join the stairs with the crank, climb, fight the keeper, light the beacon."""
    if not d.interact(h, "broken_stairs", "use"):
        assert d.over, "the stairs could not be joined"      # the hero died crossing the hall: a real defeat
        return
    d.travel(h, "stairs", HALL_STAIRS)
    assert d.pt.scene == "beacon"
    d.goto(h, (7, 3), near=True)          # walks into the keeper's sight: combat starts on the way
    d.fight()
    if d.over or not d.hero(h).alive:
        return
    assert d.interact(h, "lens", "use")
    assert d.interact(h, "lens", "pull")
    assert d.pt.flags.get("bt_beacon_lit")
    d.travel(h, "light", BEACON_ROOF)


def fight_route(version: CampaignVersion, *, seed: int, heroes: list[dict] | None = None, mode: str = "solo",
                abilities: bool = False) -> Driver:
    """Front door: rusty key -> shed -> code note -> gate -> fight the hall watch -> archive -> stairs -> keeper."""
    heroes = heroes or [template_hero("tarn", STRONG, "Тарн")]
    d = Driver(version, heroes, mode=mode, seed=seed, abilities=abilities)
    h = heroes[0]["id"]
    d.goto(h, (3, 8))                                   # the campfire area: the prepared drop trigger
    assert d.interact(h, "rusty_key", "take")
    assert d.interact(h, "shed_door", "unlock")
    assert d.interact(h, "shed_door", "open")
    if d.over:
        return d
    assert d.interact(h, "shed_chest", "open")
    d.take(h, "shed_chest")
    assert d.owns(h, "bt.key.ring_code")
    assert d.interact(h, "gate", "unlock")
    assert d.interact(h, "gate", "open")
    d.travel(h, "gate", YARD_GATE_IN)
    assert d.pt.scene == "hall"
    d.goto(h, (12, 4), near=True)                       # into the watch's sight
    d.fight()
    if d.over or not d.hero(h).alive:
        return d
    d.travel(h, "hatch", HALL_TRAPDOOR)
    assert d.pt.scene == "archive"
    _archive_loot(d, h, lever=False)
    d.travel(h, "hatch", ARCHIVE_TRAPDOOR)
    assert d.pt.scene == "hall"
    _top(d, h)
    return d


def sneak_route(version: CampaignVersion, *, seed: int, heroes: list[dict] | None = None, mode: str = "solo",
                abilities: bool = False) -> Driver:
    """Down the dry well (one way), lever in the archive, side gallery past the watch, stairs, keeper."""
    heroes = heroes or [template_hero("mira", STRONG, "Мира")]
    d = Driver(version, heroes, mode=mode, seed=seed, abilities=abilities)
    h = heroes[0]["id"]
    d.travel(h, "well", YARD_WELL)
    assert d.pt.scene == "archive"
    _archive_loot(d, h, lever=True)
    d.travel(h, "hatch", ARCHIVE_TRAPDOOR)
    assert d.pt.scene == "hall"
    d.goto(h, (22, 8))
    assert d.interact(h, "gallery_gate", "open")
    d.goto(h, HALL_LANDING)
    _top(d, h)
    return d


def dark_route(version: CampaignVersion, *, seed: int) -> Driver:
    """Explicit negative ending: shut the beacon's oil valve and leave — the dam is never warned."""
    d = Driver(version, [template_hero("mira", WEAK, "Мира")], mode="solo", seed=seed)
    d.travel("mira", "well", YARD_WELL)
    assert d.interact("mira", "valve", "use")
    assert d.pt.flags.get("bt_oil_cut")
    d.travel("mira", "dark", ARCHIVE_DARK_EXIT)
    return d


def reckless_route(version: CampaignVersion, *, seed: int) -> Driver:
    """A weak lone hero walks into the hall watch and fights to the end (death is permanent)."""
    d = Driver(version, [template_hero("vel", WEAK, "Вел")], mode="solo", seed=seed)
    try:
        d.goto("vel", (3, 8))
        if not d.interact("vel", "gate", "read"):     # one try (D34), then the loud way
            if not d.interact("vel", "gate", "force") and not d.over:
                # both risky tries failed: the prepared key route still opens the gate (no soft-lock)
                assert d.interact("vel", "rusty_key", "take")
                assert d.interact("vel", "shed_door", "unlock")
                assert d.interact("vel", "shed_door", "open")
                assert d.interact("vel", "shed_chest", "open")
                d.take("vel", "shed_chest")
                assert d.interact("vel", "gate", "unlock")
        if d.over:
            return d
        if d.obj("gate").state == "closed":
            d.interact("vel", "gate", "open")
        d.travel("vel", "gate", YARD_GATE_IN)
        d.goto("vel", (12, 4), near=True)
        d.fight()
    except Stuck:
        pass
    return d
