"""Validation + geometric dependency search (M05, U04; master task §5.3)."""

from __future__ import annotations

from app.game.catalog import Catalog, Condition, Interaction, ItemDef, WorldObjectDef
from app.game.validate import has_errors, validate_campaign, validate_campaign_data, validate_map
from app.game.world import EventPool, MapDef, Point, Trigger

from .maps_factory import ascii_map, campaign, cat, codes, maps_of, pl, scene, terminal_room, tr, two_rooms


def _hall_vault(placements, *, vault_two_way=False):
    m, k = two_rooms()
    v = terminal_room()
    s = scene("hall", m, placements(k))
    t = scene("vault", v, role="terminal", outcome="victory")
    return campaign([s, t], [tr("t1", "hall", "exit", "vault", "entry", two_way=vault_two_way)]), maps_of(m, v)


def test_key_before_door_passes():
    c, maps = _hall_vault(lambda k: [pl("door1", "door.red", k["d"]), pl("key1", "key.red", k["k"])])
    iss = validate_campaign(c, maps, cat())
    assert not has_errors(iss), iss
    assert {"terminal_reachable", "no_soft_lock", "dependency_search"} <= codes(iss, "ok")


def test_key_behind_its_own_door_is_error():
    c, maps = _hall_vault(lambda k: [pl("door1", "door.red", k["d"]), pl("key1", "key.red", k["q"])])
    iss = validate_campaign(c, maps, cat())
    errs = {i.code: i for i in iss if i.level == "error"}
    assert "no_terminal_reachable" in errs
    assert errs["key_behind_own_door"].scene == "hall" and errs["key_behind_own_door"].ref == "door1"
    assert "terminal_reachable" not in codes(iss, "ok")


def test_key_missing_entirely_is_error():
    c, maps = _hall_vault(lambda k: [pl("door1", "door.red", k["d"])])
    iss = validate_campaign(c, maps, cat())
    assert {"no_terminal_reachable", "key_missing"} <= codes(iss, "error")


def test_door_with_campaign_open_group_override():
    # The map door needs open.red, the campaign rebinds it to open.blue: the red key no longer works.
    c, maps = _hall_vault(lambda k: [pl("door1", "door.red", k["d"], open_group="open.blue"), pl("key1", "key.red", k["k"])])
    assert "no_terminal_reachable" in codes(validate_campaign(c, maps, cat()), "error")
    c, maps = _hall_vault(lambda k: [pl("door1", "door.red", k["d"], open_group="open.blue"), pl("key1", "key.blue", k["k"])])
    assert not has_errors(validate_campaign(c, maps, cat()))


A_ROWS = [
    "##########",
    "#E.b#...X#",
    "#...d....#",
    "#X..#....#",
    "##########",
]
B_ROWS = [
    "########",
    "#E.#..X#",
    "#..e.r.#",
    "########",
]


def _chain(with_blue_key=True, two_way=True):
    a, ka = ascii_map("m.a", A_ROWS)
    b, kb = ascii_map("m.b", B_ROWS)
    v = terminal_room()
    sa = [pl("door_red", "door.red", ka["d"])] + ([pl("kblue", "key.blue", ka["b"])] if with_blue_key else [])
    sb = [pl("door_blue", "door.blue", kb["e"]), pl("kred", "key.red", kb["r"])]
    c = campaign([scene("a", a, sa), scene("b", b, sb), scene("vault", v, role="terminal", outcome="victory")],
                 [tr("ab", "a", "exit2", "b", "entry", two_way=two_way), tr("win", "a", "exit", "vault", "entry", two_way=False)])
    return c, maps_of(a, b, v)


def test_chain_across_two_maps():
    c, maps = _chain()
    iss = validate_campaign(c, maps, cat())
    assert not has_errors(iss), [i for i in iss if i.level == "error"]
    c, maps = _chain(with_blue_key=False)
    iss = validate_campaign(c, maps, cat())
    assert "no_terminal_reachable" in codes(iss, "error")
    assert "key_missing" in codes(iss, "error")


def _cycle(with_return: bool):
    a, ka = ascii_map("m.a", A_ROWS)
    b, kb = ascii_map("m.b", B_ROWS)
    v = terminal_room()
    ts = [tr("ab", "a", "exit2", "b", "entry", two_way=False), tr("win", "a", "exit", "vault", "entry", two_way=False)]
    if with_return:
        ts.append(tr("ba", "b", "exit", "a", "entry", two_way=False))
    c = campaign([scene("a", a, [pl("door_red", "door.red", ka["d"])]), scene("b", b, [pl("kred", "key.red", kb["r"])]),
                  scene("vault", v, role="terminal", outcome="victory")], ts)
    return c, maps_of(a, b, v)


def test_return_cycle_of_one_way_transitions_passes():
    c, maps = _cycle(with_return=True)
    iss = validate_campaign(c, maps, cat())
    assert not has_errors(iss), [i for i in iss if i.level == "error"]


def test_one_way_optional_branch_holding_the_only_mandatory_key_is_error():
    c, maps = _cycle(with_return=False)
    iss = validate_campaign(c, maps, cat())
    errs = codes(iss, "error")
    assert "no_terminal_reachable" in errs
    assert "key_in_one_way_branch" in errs


def _quest(trigger_in: str):
    a, ka = ascii_map("m.a", A_ROWS)
    b, kb = ascii_map("m.b", B_ROWS)
    v = terminal_room()
    start = Trigger(id="give", source="scene_enter", ops=[{"op": "start_quest", "quest": "quest.altar"}])
    sa = scene("a", a, [pl("altar", "altar.stone", ka["b"])], triggers=[start] if trigger_in == "a" else [])
    sb = scene("b", b, [], triggers=[start] if trigger_in == "b" else [])
    c = campaign([sa, sb, scene("vault", v, role="terminal", outcome="victory")],
                 [tr("ab", "a", "exit2", "b", "entry", two_way=False), tr("win", "b", "exit", "vault", "entry", two_way=False)],
                 quests=[{"quest": "quest.altar"}])
    return c, maps_of(a, b, v)


def test_quest_target_only_reachable_before_activation_is_error():
    c, maps = _quest("b")
    iss = validate_campaign(c, maps, cat())
    bad = [i for i in iss if i.code == "quest_target_before_activation"]
    assert bad and bad[0].level == "error" and bad[0].ref == "quest.altar"
    c, maps = _quest("a")
    iss = validate_campaign(c, maps, cat())
    assert "quest_reachable" in codes(iss, "ok")
    assert not has_errors(iss)


SERIES = [
    "#############",
    "#E.k#...#..X#",
    "#.j.d...e...#",
    "#...#...#...#",
    "#############",
]


def _series(keys: int):
    m, k = ascii_map("m.series", SERIES)
    v = terminal_room()
    ps = [pl("d1", "door.red.consume", k["d"]), pl("d2", "door.red.consume", k["e"])]
    ps += [pl(f"key{i}", "key.red", k["kj"[i]]) for i in range(keys)]
    c = campaign([scene("s", m, ps), scene("vault", v, role="terminal", outcome="victory")],
                 [tr("win", "s", "exit", "vault", "entry", two_way=False)])
    return c, maps_of(m, v)


def test_consumable_key_with_two_doors_is_counted():
    c, maps = _series(keys=1)
    iss = validate_campaign(c, maps, cat())
    assert "no_terminal_reachable" in codes(iss, "error")       # a monotone BFS would wrongly pass
    c, maps = _series(keys=2)
    assert not has_errors(validate_campaign(c, maps, cat()))


PARALLEL = [
    "#########",
    "#E.k#..X#",
    "#...d...#",
    "#...#####",
    "#...e..##",
    "#########",
]


def test_consumable_key_spent_on_the_wrong_door_is_a_soft_lock():
    m, k = ascii_map("m.par", PARALLEL)
    v = terminal_room()
    c = campaign([scene("s", m, [pl("d1", "door.red.consume", k["d"]), pl("d2", "door.red.consume", k["e"]),
                                 pl("key", "key.red", k["k"])]),
                  scene("vault", v, role="terminal", outcome="victory")],
                 [tr("win", "s", "exit", "vault", "entry", two_way=False)])
    iss = validate_campaign(c, maps_of(m, v), cat())
    assert "terminal_reachable" in codes(iss, "ok")
    soft = [i for i in iss if i.code == "soft_lock"]
    assert soft and soft[0].level == "error" and "d2" in soft[0].message


def test_mandatory_point_in_a_wall_is_error():
    m, _ = ascii_map("m.w", ["#####", "#...#", "#####"], extra_points={"entry": ("entry", (0, 1))})
    v = terminal_room()
    c = campaign([scene("s", m), scene("vault", v, role="terminal", outcome="victory")], [tr("t", "s", "entry", "vault", "entry")])
    iss = validate_campaign(c, maps_of(m, v), cat())
    walls = [i for i in iss if i.code == "point_in_wall"]
    assert walls and walls[0].level == "error" and walls[0].ref == "entry" and walls[0].scene == "s"
    # an unused point in a wall is only a warning; the standalone map check treats entries as mandatory
    assert [i.level for i in validate_map(m) if i.code == "point_in_wall"] == ["error"]


def test_empty_event_pool_is_error_and_incompatible_candidates_are_explained():
    m, _ = two_rooms()
    v = terminal_room()
    pool = EventPool(id="wild", groups=["events.scifi"], size=2)
    c = campaign([scene("hall", m, event_pool=pool), scene("vault", v, role="terminal", outcome="victory")],
                 [tr("t", "hall", "exit", "vault", "entry")])
    iss = validate_campaign(c, maps_of(m, v), cat())
    assert "empty_pool" in codes(iss, "error")
    assert any(i.code == "candidate_rejected" and "scifi" in i.message for i in iss)


def test_unsupported_definition_and_duplicate_names_are_errors():
    catalog = cat()
    defs = dict(catalog.defs)
    defs["relic.odd"] = ItemDef(id="relic.odd", name="Odd relic", kind="item", status="research_candidate")
    defs["gem.copy"] = ItemDef(id="gem.copy", name="  RUBY ", kind="item")
    catalog = Catalog(defs=defs)
    c, maps = _hall_vault(lambda k: [pl("door1", "door.red", k["d"]), pl("key1", "key.red", k["k"]),
                                     pl("r", "relic.odd", (2, 2)), pl("g1", "gem.ruby", (2, 3)), pl("g2", "gem.copy", (3, 3))])
    iss = validate_campaign(c, maps, catalog)
    assert {"unsupported_definition", "duplicate_name"} <= codes(iss, "error")
    draft = validate_campaign(c, maps, catalog, published=False)
    assert [i.level for i in draft if i.code == "unsupported_definition"] == ["warning"]


def test_broken_references_are_reported_with_scene_and_ref():
    c, maps = _hall_vault(lambda k: [pl("x", "no.such.def", k["k"])])
    c = c.model_copy(update={"transitions": c.transitions + [
        tr("bad", "hall", "nowhere", "vault", "entry")]})
    iss = validate_campaign(c, maps, cat())
    errs = {i.code: i for i in iss if i.level == "error"}
    assert errs["ref_missing"].ref == "no.such.def"
    assert errs["transition_point_missing"].ref == "bad" and errs["transition_point_missing"].scene == "hall"
    assert "analysis_skipped" in codes(iss, "warning")
    missing_map = c.model_copy(update={"scenes": [c.scenes[0].model_copy(update={"map_version": 9}), c.scenes[1]]})
    assert "map_version_missing" in codes(validate_campaign(missing_map, maps, cat()), "error")


def test_schema_errors_become_issues():
    iss = validate_campaign_data({"id": "Bad Id!", "name": ""}, {}, cat())
    assert iss and all(i.level == "error" and i.code == "schema" for i in iss)


def test_blind_mode_anonymises_messages():
    c, maps = _hall_vault(lambda k: [pl("door1", "door.red", k["d"]), pl("key1", "key.red", k["q"])])
    iss = validate_campaign(c, maps, cat(), blind=True)
    assert has_errors(iss)
    for i in iss:
        text = (i.message + str(i.scene) + str(i.ref)).lower()
        for secret in ("door1", "red door", "red key", "key1", "hall", "vault", "open.red"):
            assert secret not in text, (secret, i)
        assert i.ref is None
    assert {i.scene for i in iss if i.scene} <= {"scene-1", "scene-2"}


def test_analysis_limit_is_a_warning_never_a_false_ok():
    c, maps = _series(keys=1)
    iss = validate_campaign(c, maps, cat(), max_states=1)
    assert "analysis_limit" in codes(iss, "warning")
    assert "terminal_reachable" not in codes(iss, "ok")
    assert "no_terminal_reachable" not in codes(iss, "error")
    assert "dependency_search" not in codes(iss, "ok")


def test_stat_requirement_on_the_only_route_is_refused():
    """Audit-2 P4 supersedes the old 'undecided -> warning': strength 3 behind the only door to the ending is above
    what an allowed hero may start with (custom heroes from 0), so a legal party may never finish: error."""
    catalog = cat()
    defs = dict(catalog.defs)
    defs["door.heavy"] = WorldObjectDef(id="door.heavy", name="Heavy door", kind="world_object", subtype="door",
                                        states=["closed", "open"], initial_state="closed", blocks_movement={"closed": True},
                                        interactions=[Interaction(action="force", to_state="open",
                                                                  condition=Condition(stat_at_least={"strength": 3}))])
    c, maps = _hall_vault(lambda k: [pl("door1", "door.heavy", k["d"])])
    iss = validate_campaign(c, maps, Catalog(defs=defs))
    assert "ending_needs_party_stats" in codes(iss, "error")
    assert "terminal_reachable" not in codes(iss, "ok")


def test_no_grid_scenes_are_structural_only():
    a = MapDef(id="m.ng", name="Tavern", points=[Point(id="entry", kind="entry"), Point(id="exit", kind="exit")])
    b = MapDef(id="m.ng2", name="End", points=[Point(id="entry", kind="entry")])
    c = campaign([scene("tavern", a, [pl("k", "key.red", None)]), scene("end", b, role="terminal", outcome="victory")],
                 [tr("go", "tavern", "exit", "end", "entry", condition=Condition(has_item="key.red"))])
    iss = validate_campaign(c, maps_of(a, b), cat())
    assert not has_errors(iss), iss
    assert "terminal_reachable" in codes(iss, "ok")
    assert "geometry_not_verified" in codes(iss, "warning")


def test_free_table_needs_no_ending():
    m, _ = two_rooms()
    c = campaign([scene("hall", m)], kind="free_table")
    iss = validate_campaign(c, maps_of(m), cat())
    assert not has_errors(iss)
    assert "no_terminal_scene" not in codes(iss)


def test_npc_in_wall_and_object_on_wall():
    m, k = two_rooms()
    v = terminal_room()
    c = campaign([scene("hall", m, [pl("gob", "goblin.scout", (0, 1)), pl("lever", "lever.gate", (4, 1))]),
                  scene("vault", v, role="terminal", outcome="victory")], [tr("t", "hall", "exit", "vault", "entry")])
    iss = {i.ref: i for i in validate_campaign(c, maps_of(m, v), cat()) if i.code in ("placement_in_wall", "placement_on_wall")}
    assert iss["gob"].level == "error"
    assert iss["lever"].level == "warning"


def test_validation_never_mutates_inputs():
    c, maps = _chain()
    before = (c.model_dump_json(), {k: m.model_dump_json() for k, m in maps.items()})
    validate_campaign(c, maps, cat())
    assert before == (c.model_dump_json(), {k: m.model_dump_json() for k, m in maps.items()})


def test_point_cell_without_cell_on_grid():
    m, _ = ascii_map("m.p", ["#####", "#E.X#", "#####"], extra_points={})
    m2 = m.model_copy(update={"points": m.points + [Point(id="ghost", kind="spawn", cell=None)]})
    assert any(i.code == "point_without_cell" for i in validate_map(m2))
