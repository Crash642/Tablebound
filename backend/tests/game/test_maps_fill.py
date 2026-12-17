"""Dependency reservation, group filling, partial regeneration (M03, M04, U03, V1 preparation part)."""

from __future__ import annotations

from app.game import rules
from app.game.capacity import compute_capacity, effective_placements
from app.game.catalog import Catalog, GroupDef
from app.game.fill import GroupRequest, candidates, fill_campaign, regenerate_scene, resolve_dependencies
from app.game.validate import has_errors, validate_campaign

from .maps_factory import (
    ascii_map,
    campaign,
    cat,
    codes,
    maps_of,
    pl,
    region,
    scene,
    terminal_room,
    tr,
    two_rooms,
)

RS = rules.BUILTIN


def _door_only(door="door.red", extra=()):
    m, k = two_rooms()
    v = terminal_room()
    c = campaign([scene("hall", m, [pl("door1", door, k["d"]), *extra]), scene("vault", v, role="terminal", outcome="victory")],
                 [tr("t1", "hall", "exit", "vault", "entry", two_way=False)])
    return c, maps_of(m, v), k


def test_dependencies_are_listed():
    c, maps, _ = _door_only()
    deps = resolve_dependencies(c, maps, cat())
    assert [(d.scene, d.ref, d.kind, d.group) for d in deps] == [("hall", "door1", "open", "open.red")]


def test_reservation_places_the_key_before_the_door():
    c, maps, k = _door_only()
    before = c.model_dump_json()
    assert "no_terminal_reachable" in codes(validate_campaign(c, maps, cat()), "error")
    res = fill_campaign(c, maps, cat(), seed=3)
    assert c.model_dump_json() == before                         # input never mutated
    keys = [p for p in res.campaign.scenes[0].placements if p.ref == "key.red"]
    assert len(keys) == 1 and keys[0].cell.x < k["d"][0] and not keys[0].pinned
    assert res.changed_scenes == ["hall"]
    assert not has_errors(validate_campaign(res.campaign, maps, cat()))
    again = fill_campaign(c, maps, cat(), seed=3)
    assert again.campaign.model_dump_json() == res.campaign.model_dump_json()


def test_reservation_keeps_a_pinned_key_behind_its_door_and_adds_a_reachable_one():
    c, maps, k = _door_only(extra=[pl("pinned_key", "key.red", (6, 3), pinned=True)])
    res = fill_campaign(c, maps, cat(), seed=1)
    ps = {p.id: p for p in res.campaign.scenes[0].placements}
    assert ps["pinned_key"] == c.scenes[0].placements[1]
    added = [p for p in ps.values() if p.ref == "key.red" and p.id != "pinned_key"]
    assert added and added[0].cell.x < k["d"][0]
    assert not has_errors(validate_campaign(res.campaign, maps, cat()))


SERIES = [
    "##############",
    "#E...#...#...X#",
    "#....d...e....#",
    "#....#...#....#",
    "##############",
]


def test_reservation_counts_consumed_keys():
    rows = [r[:14] for r in SERIES]
    m, k = ascii_map("m.series", rows)
    v = terminal_room()
    c = campaign([scene("s", m, [pl("d1", "door.red.consume", k["d"]), pl("d2", "door.red.consume", k["e"])]),
                  scene("vault", v, role="terminal", outcome="victory")], [tr("win", "s", "exit", "vault", "entry", two_way=False)])
    res = fill_campaign(c, maps_of(m, v), cat(), seed=2)
    keys = [p for p in res.campaign.scenes[0].placements if p.ref == "key.red"]
    assert len(keys) == 2
    assert keys[0].cell.x < k["d"][0]                          # first key before the first door
    assert keys[1].cell.x < k["e"][0]                          # second key before the second door
    assert not has_errors(validate_campaign(res.campaign, maps_of(m, v), cat()))


def test_reservation_refuses_when_desired_region_lies_behind_the_door():
    m, k = ascii_map("m.rooms", ["#########", "#E.k#q..#", "#...d..X#", "#...#...#", "#########"],
                     regions=[region("keys_here", 5, 1, 3, 3, kinds=["key"])])
    v = terminal_room()
    c = campaign([scene("hall", m, [pl("door1", "door.red", k["d"])]), scene("vault", v, role="terminal", outcome="victory")],
                 [tr("t1", "hall", "exit", "vault", "entry", two_way=False)])
    res = fill_campaign(c, maps_of(m, v), cat(), seed=0)
    bad = [i for i in res.issues if i.code == "reserve_failed"]
    assert bad and bad[0].level == "error" and "outside_allowed_area" in bad[0].message
    assert not any(p.ref == "key.red" for p in res.campaign.scenes[0].placements)


def test_containers_filled_from_group_with_seed_without_incompatible_candidates():
    m, k = two_rooms()
    c = campaign([scene("hall", m, [pl("chest1", "chest.supplies", k["k"]), pl("chest2", "chest.supplies", (2, 3))])],
                 kind="free_table")
    seen = set()
    for seed in range(30):
        res = fill_campaign(c, maps_of(m), cat(), seed=seed)
        for p in res.campaign.scenes[0].placements:
            assert len(p.contents) == 2 and len(set(p.contents)) == 2
            assert "gadget.laser" not in p.contents
            seen.update(p.contents)
        assert any(i.code == "candidate_rejected" and "Laser" in i.message for i in res.issues)
    assert seen == {"potion.small", "gem.ruby", "coin.pouch"}
    a = fill_campaign(c, maps_of(m), cat(), seed=4).campaign
    b = fill_campaign(c, maps_of(m), cat(), seed=4).campaign
    assert a == b


def test_candidates_reject_with_reasons():
    ok, notes = candidates(cat(), "fill.supplies", "fantasy")
    assert "gadget.laser" not in ok and any("setting scifi" in n for n in notes)
    ok, notes = candidates(cat(), "fill.supplies", "scifi")
    assert ok == ["gadget.laser"]


def test_empty_fill_pool_is_error():
    m, k = two_rooms()
    c = campaign([scene("hall", m, [pl("odd", "chest.empty_pool", k["k"])])], kind="free_table")
    res = fill_campaign(c, maps_of(m), cat(), seed=0)
    errs = [i for i in res.issues if i.code == "empty_pool"]
    assert errs and errs[0].level == "error" and errs[0].ref == "odd"
    assert res.campaign.scenes[0].placements[0].contents == []


def test_pinned_container_contents_untouched_and_map_base_object_overridden_not_mutated():
    chest = pl("base_chest", "chest.supplies", (2, 2))
    m, k = ascii_map("m.base", ["#########", "#E.k#q..#", "#...d..X#", "#...#...#", "#########"], objects=[chest])
    before = m.model_dump_json()
    c = campaign([scene("hall", m, [pl("mine", "chest.supplies", (2, 3), pinned=True, contents=["gem.ruby"])])],
                 kind="free_table")
    res = fill_campaign(c, maps_of(m), cat(), seed=9)
    assert m.model_dump_json() == before
    ps = {p.id: p for p in res.campaign.scenes[0].placements}
    assert ps["mine"].contents == ["gem.ruby"]
    assert len(ps["base_chest"].contents) == 2                  # override placement in the campaign layer
    assert m.objects[0].contents == []


def test_group_requests_respect_capacity_and_refuse_beyond_it():
    m, _ = ascii_map("m.small", ["#######", "#E...X#", "#.....#", "#.....#", "#######"])
    c = campaign([scene("s", m)], kind="free_table")
    budget = compute_capacity(m, RS).budgets["enemies"]
    res = fill_campaign(c, maps_of(m), cat(), seed=0, requests=[GroupRequest("s", "enc.goblins", count=10)])
    placed = [p for p in res.campaign.scenes[0].placements if p.ref == "goblin.scout"]
    assert len(placed) == budget < 10
    assert any(i.code == "capacity_refused" for i in res.issues)


def test_group_request_honours_desired_region():
    catalog = cat()
    defs = dict(catalog.defs)
    defs["grp.chests"] = GroupDef(id="grp.chests", name="Chests", kind="group", purpose="fill", members=["chest.supplies"])
    catalog = Catalog(defs=defs)
    rows = ["#" * 20] + ["#E" + "." * 17 + "#"] + ["#" + "." * 18 + "#"] * 7 + ["#" + "." * 17 + "X#"] + ["#" * 20]
    m, _ = ascii_map("m.big", rows, regions=[region("east", 12, 1, 3, 2, kinds=["container"])])
    assert compute_capacity(m, RS).budgets["containers"] >= 2
    c = campaign([scene("s", m)], kind="free_table")
    res = fill_campaign(c, maps_of(m), catalog, seed=0, requests=[GroupRequest("s", "grp.chests", count=2)])
    chests = [p for p in res.campaign.scenes[0].placements if p.ref == "chest.supplies"]
    assert len(chests) == 2 and all(12 <= p.cell.x <= 14 and 1 <= p.cell.y <= 2 for p in chests)
    res2 = fill_campaign(c, maps_of(m), catalog, seed=0, requests=[GroupRequest("s", "grp.chests", count=2, region="nope")])
    assert any(i.code == "placement_refused" and "does not exist" in i.message for i in res2.issues)


def _two_scene_campaign():
    a, ka = two_rooms("m.a")
    b, kb = two_rooms("m.b")
    v = terminal_room()
    c = campaign([scene("a", a, [pl("chest_a", "chest.supplies", ka["k"]), pl("door_a", "door.red", ka["d"]),
                                 pl("keep", "chest.supplies", (2, 3), pinned=True, contents=["coin.pouch"])]),
                  scene("b", b, [pl("chest_b", "chest.supplies", kb["k"]), pl("door_b", "door.blue", kb["d"])]),
                  scene("vault", v, role="terminal", outcome="victory")],
                 [tr("ab", "a", "exit", "b", "entry", two_way=False), tr("win", "b", "exit", "vault", "entry", two_way=False)])
    return c, maps_of(a, b, v)


def test_partial_regeneration_keeps_pinned_and_other_scenes_byte_identical():
    c, maps = _two_scene_campaign()
    base = fill_campaign(c, maps, cat(), seed=1, requests=[GroupRequest("a", "reward.loose", 2),
                                                           GroupRequest("b", "reward.loose", 2)])
    assert not has_errors(validate_campaign(base.campaign, maps, cat()))
    before = base.campaign.model_dump_json()
    snap_b = base.campaign.scenes[1].model_dump_json()
    snap_v = base.campaign.scenes[2].model_dump_json()
    keep = next(p for p in base.campaign.scenes[0].placements if p.id == "keep")
    changed = False
    for seed in range(2, 8):
        res = regenerate_scene(base.campaign, "a", maps, cat(), seed=seed, requests=[GroupRequest("a", "reward.loose", 2)])
        assert base.campaign.model_dump_json() == before          # input untouched
        assert res.campaign.scenes[1].model_dump_json() == snap_b
        assert res.campaign.scenes[2].model_dump_json() == snap_v
        assert next(p for p in res.campaign.scenes[0].placements if p.id == "keep") == keep
        assert res.changed_scenes == ["a"]
        assert not has_errors(res.issues), [i for i in res.issues if i.level == "error"]
        changed |= res.campaign.scenes[0] != base.campaign.scenes[0]
    assert changed


def test_regeneration_re_reserves_a_key_another_scene_depends_on():
    # Scene b: the entry stands right at the door (only reserved cells before it), so the blue key
    # can only be reserved in scene a (two-way link). Regenerating a must put it back into a.
    a, ka = two_rooms("m.a")
    b, kb = ascii_map("m.b", ["#######", "#Ed..X#", "#######"])
    v = terminal_room()
    c = campaign([scene("a", a, [pl("chest_a", "chest.supplies", ka["k"])]),
                  scene("b", b, [pl("door_b", "door.blue", kb["d"])]), scene("vault", v, role="terminal", outcome="victory")],
                 [tr("ab", "a", "exit", "b", "entry"), tr("win", "b", "exit", "vault", "entry", two_way=False)])
    maps = maps_of(a, b, v)
    base = fill_campaign(c, maps, cat(), seed=1)
    assert [(s.id, p.ref) for s in base.campaign.scenes for p in s.placements if p.ref == "key.blue"] == [("a", "key.blue")]
    assert not has_errors(validate_campaign(base.campaign, maps, cat()))
    for seed in range(5):
        res = regenerate_scene(base.campaign, "a", maps, cat(), seed=seed)
        assert not has_errors(res.issues), [i for i in res.issues if i.level == "error"]
        assert res.campaign.scenes[1].model_dump_json() == base.campaign.scenes[1].model_dump_json()
        assert [p.ref for p in res.campaign.scenes[0].placements].count("key.blue") == 1
    # regenerating b alone cannot place the key (b has no eligible cell before its door): explicit error,
    # the other scenes are not touched to repair it silently
    stripped = c.model_copy(update={"scenes": [base.campaign.scenes[0].model_copy(update={"placements": [
        p for p in base.campaign.scenes[0].placements if p.ref != "key.blue"]}), c.scenes[1], c.scenes[2]]})
    res = regenerate_scene(stripped, "b", maps, cat(), seed=0)
    assert "reserve_failed" in codes(res.issues, "error")
    assert res.campaign.scenes[0] == stripped.scenes[0]
    assert [p.id for p in res.campaign.scenes[1].placements] == ["door_b"]     # author's unpinned door kept


def test_regeneration_of_missing_scene_is_an_issue():
    c, maps = _two_scene_campaign()
    res = regenerate_scene(c, "nope", maps, cat(), seed=1)
    assert codes(res.issues, "error") == {"scene_missing"}


def test_trigger_gift_group_resolved_seeded():
    from app.game.world import Trigger
    m, _ = two_rooms()
    t = Trigger(id="gift", source="scene_enter", ops=[{"op": "give_item", "group": "reward.loose"}])
    c = campaign([scene("hall", m, triggers=[t])], kind="free_table")
    r1 = fill_campaign(c, maps_of(m), cat(), seed=3).campaign
    op = r1.scenes[0].triggers[0].ops[0]
    assert op.item in ("potion.small", "coin.pouch") and op.group == "reward.loose"
    assert fill_campaign(c, maps_of(m), cat(), seed=3).campaign == r1


def test_effective_placements_override_order():
    chest = pl("base_chest", "chest.supplies", (2, 2))
    m, _ = ascii_map("m.o", ["#####", "#E.X#", "#...#", "#####"], objects=[chest])
    s = scene("s", m, [pl("base_chest", "chest.supplies", (2, 2), contents=["gem.ruby"]), pl("extra", "coin.pouch", (1, 2))])
    eff = effective_placements(s, m)
    assert [p.id for p in eff] == ["base_chest", "extra"] and eff[0].contents == ["gem.ruby"]
