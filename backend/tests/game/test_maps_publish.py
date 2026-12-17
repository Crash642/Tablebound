"""Local publication: immutable CampaignVersion, deterministic hash, refusal on errors (A05, U04)."""

from __future__ import annotations

import pytest

from app.game.catalog import Catalog
from app.game.fill import fill_campaign
from app.game.publish import PublishRefused, publish_campaign, version_hash
from app.game.world import EventPool

from .maps_factory import ascii_map, campaign, cat, maps_of, pl, scene, terminal_room, tr, two_rooms


def _draft(seed=7, chest_map=None):
    m, k = chest_map or two_rooms()
    v = terminal_room()
    c = campaign([scene("hall", m, [pl("door1", "door.red", k["d"]), pl("key1", "key.red", k["k"]),
                                    pl("chest", "chest.supplies", (2, 3))],
                        event_pool=EventPool(id="local", groups=["events.wild"], size=3)),
                  scene("vault", v, role="terminal", outcome="victory")],
                 [tr("t1", "hall", "exit", "vault", "entry", two_way=False)], seed=seed,
                 global_events=EventPool(id="global", events=["event.rain", "event.blessing", "event.ambush"]))
    return c, maps_of(m, v)


def test_same_inputs_and_seed_give_the_same_hash():
    c, maps = _draft()
    v1 = publish_campaign(c, maps, cat())
    v2 = publish_campaign(c, maps, cat())
    assert v1.content_hash == v2.content_hash and len(v1.content_hash) == 64
    assert v1.model_dump_json() == v2.model_dump_json()
    assert version_hash(v1) == v1.content_hash
    hashes = {publish_campaign(c, maps, cat(), seed=s).content_hash for s in range(6)}
    assert len(hashes) > 1
    assert publish_campaign(c, maps, cat(), version=2).content_hash == v1.content_hash


def test_published_version_is_resolved_and_pins_only_referenced_definitions():
    c, maps = _draft()
    v = publish_campaign(c, maps, cat())
    hall = v.campaign.scenes[0]
    chest = next(p for p in hall.placements if p.id == "chest")
    assert len(chest.contents) == 2 and "gadget.laser" not in chest.contents
    assert next(p for p in hall.placements if p.id == "door1").open_group == "open.red"
    assert len(hall.event_pool.events) == 3 and "event.laser_storm" not in hall.event_pool.events
    assert sorted(v.campaign.global_events.events) == ["event.ambush", "event.blessing", "event.rain"]
    assert set(v.maps) == {"m.rooms@1", "m.vault@1"}
    assert {"door.red", "key.red", "open.red", "chest.supplies", "fill.supplies"} <= set(v.defs)
    assert "quest.ruby" not in v.defs and "door.blue" not in v.defs and "goblin.scout" not in v.defs
    assert v.ruleset == "builtin-fallback" and v.seed == 7
    assert not [i for i in v.issues if i.level == "error"]


def test_publication_refused_on_validation_error():
    m, k = two_rooms()
    v = terminal_room()
    c = campaign([scene("hall", m, [pl("door1", "door.red", k["d"]), pl("key1", "key.red", k["q"])]),
                  scene("vault", v, role="terminal", outcome="victory")], [tr("t1", "hall", "exit", "vault", "entry", two_way=False)])
    with pytest.raises(PublishRefused) as e:
        publish_campaign(c, maps_of(m, v), cat())
    assert {"no_terminal_reachable", "key_behind_own_door"} <= {i.code for i in e.value.issues}
    # publication never adds the missing key on its own
    with pytest.raises(PublishRefused):
        publish_campaign(c.model_copy(update={"scenes": [c.scenes[0].model_copy(update={"placements": c.scenes[0].placements[:1]}),
                                                          c.scenes[1]]}), maps_of(m, v), cat())


def test_publication_refused_on_empty_pool():
    m, k = two_rooms()
    c = campaign([scene("hall", m, [pl("odd", "chest.empty_pool", k["k"])])], kind="free_table")
    with pytest.raises(PublishRefused) as e:
        publish_campaign(c, maps_of(m), cat())
    assert "empty_pool" in {i.code for i in e.value.issues}


def test_two_campaigns_on_one_map_do_not_mutate_the_map_or_each_other():
    base_chest = pl("base_chest", "chest.supplies", (2, 2))
    m, k = ascii_map("m.shared", ["#########", "#E.k#q..#", "#...d..X#", "#...#...#", "#########"], objects=[base_chest])
    v = terminal_room()
    snap = m.model_dump_json()
    maps = maps_of(m, v)

    def make(cid, seed, key_cell):
        c = campaign([scene("hall", m, [pl("door1", "door.red", k["d"]), pl("key1", "key.red", key_cell)]),
                      scene("vault", v, role="terminal", outcome="victory")], [tr("t1", "hall", "exit", "vault", "entry", two_way=False)], seed=seed)
        return c.model_copy(update={"id": cid})

    v1 = publish_campaign(make("c.one", 1, k["k"]), maps, cat())
    v2 = publish_campaign(make("c.two", 2, (2, 3)), maps, cat())
    assert m.model_dump_json() == snap
    assert m.objects[0].contents == [] and m.objects[0].open_group is None
    assert v1.maps["m.shared@1"] is not m and v1.maps["m.shared@1"] is not v2.maps["m.shared@1"]
    assert v1.maps["m.shared@1"].model_dump() == v2.maps["m.shared@1"].model_dump() == m.model_dump()
    c1 = next(p for p in v1.campaign.scenes[0].placements if p.id == "base_chest")
    c2 = next(p for p in v2.campaign.scenes[0].placements if p.id == "base_chest")
    assert c1.contents and c2.contents
    # editing one published version's copy changes nothing elsewhere
    v1.maps["m.shared@1"].objects.clear()
    assert m.objects and v2.maps["m.shared@1"].objects


def test_library_change_after_publication_does_not_change_the_version():
    c, maps = _draft()
    catalog = cat()
    v = publish_campaign(c, maps, catalog)
    defs = dict(catalog.defs)
    defs["key.red"] = defs["key.red"].model_copy(update={"name": "Renamed red key"})
    catalog2 = Catalog(defs=defs)
    assert v.defs["key.red"]["name"] == "Red key"
    assert version_hash(v) == v.content_hash
    v_new = publish_campaign(c, maps, catalog2, version=2)
    assert v_new.content_hash != v.content_hash


def test_blind_refusal_is_anonymised():
    m, k = two_rooms()
    v = terminal_room()
    c = campaign([scene("hall", m, [pl("door1", "door.red", k["d"]), pl("key1", "key.red", k["q"])]),
                  scene("vault", v, role="terminal", outcome="victory")], [tr("t1", "hall", "exit", "vault", "entry", two_way=False)])
    with pytest.raises(PublishRefused) as e:
        publish_campaign(c, maps_of(m, v), cat(), blind=True)
    for i in e.value.issues:
        assert "door1" not in i.message and "hall" not in str(i.scene) and i.ref is None


def test_v1_preparation_flow_fill_then_publish():
    """Workshop flow: door without a key -> reservation places it before the door -> publish passes."""
    m, k = two_rooms()
    v = terminal_room()
    c = campaign([scene("hall", m, [pl("door1", "door.red", k["d"]), pl("chest", "chest.supplies", (2, 3), pinned=True,
                                                                         contents=["gem.ruby"])]),
                  scene("vault", v, role="terminal", outcome="victory")], [tr("t1", "hall", "exit", "vault", "entry", two_way=False)])
    with pytest.raises(PublishRefused):
        publish_campaign(c, maps_of(m, v), cat())
    filled = fill_campaign(c, maps_of(m, v), cat(), seed=11).campaign
    ver = publish_campaign(filled, maps_of(m, v), cat())
    hall = ver.campaign.scenes[0]
    assert next(p for p in hall.placements if p.id == "chest").contents == ["gem.ruby"]
    key = next(p for p in hall.placements if p.ref == "key.red")
    assert key.cell.x < k["d"][0]


def test_empty_party_lists_pin_all_supported_setting_classes_and_templates():
    c, maps = _draft()
    v = publish_campaign(c, maps, cat())
    assert {"class.warden", "class.scout", "hero.old_warden", "potion.small"} <= set(v.defs)
    assert not {"class.netrunner", "class.draft", "hero.runner"} & set(v.defs)   # gadget.laser is pinned as a fill.supplies member
    # explicit lists are respected: only the listed class, templates of allowed classes only
    c2 = c.model_copy(update={"party": c.party.model_copy(update={"allowed_classes": ["class.scout"]})})
    v2 = publish_campaign(c2, maps, cat())
    assert "class.scout" in v2.defs and "class.warden" not in v2.defs and "hero.old_warden" not in v2.defs


def test_no_class_warning_and_error():
    from app.game.validate import validate_campaign
    c, maps = _draft()
    scifi = c.model_copy(update={"setting": "western"})
    iss = [i for i in validate_campaign(scifi, maps, cat()) if i.code == "no_class"]
    assert [i.level for i in iss] == ["warning"]
    bare = Catalog(defs={k: d for k, d in cat().defs.items() if d.kind != "class"})
    iss = [i for i in validate_campaign(c, maps, bare) if i.code == "no_class"]
    assert [i.level for i in iss] == ["error"]
