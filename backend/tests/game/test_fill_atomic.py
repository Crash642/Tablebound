"""Atomic random fill of a base map (audit D4-S05): a refusal never changes the draft, success really contains the
objects, a partial layout only on the explicit ``allow_partial``, «add more» keeps earlier generated objects."""

from __future__ import annotations

from app.game import rules as rules_mod
from app.game.capacity import accessible_cells, mandatory_path_cells, reserve_cells
from app.game.catalog import Catalog, GroupDef
from app.game.map_fill import REROLL_TRIES, MapFillRequest, fill_map
from app.game.testmaps import demo_catalog
from app.game.world import Cell, Grid, MapDef, Placement, Point, Rect, Region

RS = rules_mod.load()


def _catalog() -> Catalog:
    defs = dict(demo_catalog().defs)
    for g in (GroupDef(id="keys.all", name="All keys", kind="group", purpose="fill",
                       members=["key.red", "key.blue", "key.green", "key.gold"]),
              GroupDef(id="keys.red", name="Red keys", kind="group", purpose="fill", members=["key.red"]),
              GroupDef(id="rubble", name="Rubble", kind="group", purpose="fill", members=["rubble.heap"]),
              GroupDef(id="nothing", name="Nothing usable", kind="group", purpose="fill", members=["gadget.laser"])):
        defs[g.id] = g
    return Catalog(defs=defs)


CAT = _catalog()


def _map(*, objects=(), blocked=None, regions=(), exit_=True) -> MapDef:
    cols, rows = 12, 8
    rows_mask = blocked or ["." * cols] * rows
    pts = [Point(id="in", kind="entry", cell=Cell(x=0, y=0))]
    if exit_:
        pts.append(Point(id="out", kind="exit", cell=Cell(x=cols - 1, y=rows - 1)))
    return MapDef(id="map.fill", name="Fill map", grid=Grid(cols=cols, rows=rows, cell_px=64), blocked=rows_mask,
                  points=pts, regions=list(regions), objects=list(objects))


def _cells(m: MapDef, ids) -> list[tuple[int, int]]:
    return [(o.cell.x, o.cell.y) for o in m.objects if o.id in ids]


def test_success_really_contains_the_requested_objects():
    m = _map()
    r = fill_map(m, CAT, [MapFillRequest("keys.all", 5)], seed=3)
    assert r.ok and r.requested == 5 and r.placeable == 5 and r.reroll_seed is None and not r.problems
    assert len(r.placed) == 5 and len(set(r.placed)) == 5
    placed = [o for o in r.map.objects if o.id in r.placed]
    assert len(placed) == 5 and all(o.ref.startswith("key.") and o.cell is not None for o in placed)
    assert len(set(_cells(r.map, r.placed))) == 5                         # one object per cell
    assert m.objects == []                                               # the input is never modified


def test_several_groups_are_laid_out_together():
    r = fill_map(_map(), CAT, [MapFillRequest("keys.all", 3), MapFillRequest("keys.red", 2)], seed=5)
    assert r.ok and r.requested == 5 and len(r.placed) == 5
    refs = [o.ref for o in r.map.objects if o.id in r.placed]
    assert refs.count("key.red") >= 2


def test_same_seed_is_reproducible_and_another_seed_differs():
    m = _map()
    a = fill_map(m, CAT, [MapFillRequest("keys.all", 4)], seed=11)
    b = fill_map(m, CAT, [MapFillRequest("keys.all", 4)], seed=11)
    assert a.map == b.map and a.placed == b.placed
    layouts = {tuple(sorted((o.ref, o.cell.x, o.cell.y) for o in fill_map(m, CAT, [MapFillRequest("keys.all", 4)],
                                                                         seed=s).map.objects)) for s in range(11, 16)}
    assert len(layouts) > 1
    for s in range(11, 16):                                                # every seed gives a valid full layout
        assert fill_map(m, CAT, [MapFillRequest("keys.all", 4)], seed=s).ok


def test_impossible_count_is_refused_and_the_map_is_unchanged():
    nook = Region(id="nook", purpose="placement", rects=[Rect(x=6, y=4, w=1, h=1)])
    old = Placement(id="gen-keys-old", ref="key.blue", cell=Cell(x=3, y=5))        # an earlier unpinned generated
    m = _map(regions=[nook], objects=[old])
    before = m.model_copy(deep=True)
    r = fill_map(m, CAT, [MapFillRequest("keys.all", 3, "nook")], seed=1)
    assert not r.ok and r.placed == [] and r.map == before and r.map is m
    assert (r.requested, r.placeable, r.reroll_seed) == (3, 1, None)       # one cell: no seed can help
    codes = [p["code"] for p in r.problems]
    assert codes[0] == "region_full" and codes[-1] == "not_applied"
    assert "при любом зерне" in r.problems[-1]["message"] and "уменьшите количество" in r.problems[-1]["message"]
    assert m == before                                                   # no silent mutation of the input


def test_empty_pool_unknown_zone_and_no_grid_are_refused_without_a_reroll():
    m = _map()
    for rq in (MapFillRequest("nothing", 1), MapFillRequest("keys.all", 1, "nowhere")):
        r = fill_map(m, CAT, [rq], seed=2)
        assert not r.ok and r.map is m and r.reroll_seed is None and r.placeable == 0
    nogrid = MapDef(id="map.ng", name="No grid")
    r = fill_map(nogrid, CAT, [MapFillRequest("keys.all", 1)], seed=2)
    assert not r.ok and r.problems[0]["code"] == "no_grid" and r.map is nogrid


def test_allow_partial_places_what_fits_and_still_lists_the_problems():
    nook = Region(id="nook", purpose="placement", rects=[Rect(x=5, y=4, w=2, h=1)])
    m = _map(regions=[nook])
    r = fill_map(m, CAT, [MapFillRequest("keys.all", 5, "nook")], seed=4, allow_partial=True)
    assert not r.ok and len(r.placed) == 2 and r.placeable == 2 and r.requested == 5
    assert r.problems and r.problems[0]["code"] == "region_full"
    assert set(_cells(r.map, r.placed)) == {(5, 4), (6, 4)}


def test_pinned_objects_never_move_and_survive_both_success_and_refusal():
    pinned = Placement(id="gen-keys-pin", ref="key.gold", cell=Cell(x=4, y=3), pinned=True)
    loose = Placement(id="gen-keys-loose", ref="key.red", cell=Cell(x=8, y=2))
    hand = Placement(id="author-chest", ref="altar.stone", cell=Cell(x=2, y=6))
    pair = Region(id="pair", purpose="placement", rects=[Rect(x=4, y=3, w=2, h=1)])     # the pinned key takes one
    m = _map(objects=[pinned, loose, hand], regions=[pair])
    ok = fill_map(m, CAT, [MapFillRequest("keys.all", 6)], seed=9)
    assert ok.ok
    ids = {o.id: o for o in ok.map.objects}
    assert ids["gen-keys-pin"] == pinned and ids["author-chest"] == hand and "gen-keys-loose" not in ids
    assert (4, 3) not in _cells(ok.map, ok.placed) and (2, 6) not in _cells(ok.map, ok.placed)
    bad = fill_map(m, CAT, [MapFillRequest("keys.all", 3, "pair")], seed=9)    # one free cell for three keys
    assert not bad.ok and bad.map is m and bad.placeable == 1 and bad.reroll_seed is None
    assert [o.id for o in bad.map.objects] == ["gen-keys-pin", "gen-keys-loose", "author-chest"]


def test_blocked_mask_cells_are_never_used():
    mask = ["." * 12] + ["." + "#" * 10 + "."] * 6 + ["." * 12]        # a ring corridor around a solid block
    m = _map(blocked=mask)
    r = fill_map(m, CAT, [MapFillRequest("keys.all", 50)], seed=6, allow_partial=True)
    assert r.placed
    for x, y in _cells(r.map, r.placed):
        assert mask[y][x] == "."


def test_entry_reserve_and_the_passage_between_entry_and_exit_stay_free():
    m = _map()
    r = fill_map(m, CAT, [MapFillRequest("keys.all", 50)], seed=8, allow_partial=True)
    used = set(_cells(r.map, r.placed))
    targets = [(p.cell.x, p.cell.y) for p in m.points]
    assert used and not used & reserve_cells(m, RS.capacity.entry_reserve_radius)
    assert not used & mandatory_path_cells(m, targets, RS)
    acc, _ = accessible_cells(m, RS)
    assert used <= acc


def test_movement_blockers_never_cut_the_way_through():
    m = _map()
    r = fill_map(m, CAT, [MapFillRequest("rubble", 12)], seed=13, allow_partial=True)
    assert r.placed
    from app.game.capacity import entry_cells, flood
    blocked = set(_cells(r.map, r.placed))
    starts, _ = entry_cells(m)
    reach = flood(m, starts, "chebyshev" if RS.combat.adjacent == "chebyshev" else RS.combat.adjacent, blocked)
    assert (11, 7) in reach                                              # the exit is still reachable


def test_keep_generated_adds_to_the_earlier_generated_objects():
    m = _map()
    first = fill_map(m, CAT, [MapFillRequest("keys.all", 2)], seed=1)
    more = fill_map(first.map, CAT, [MapFillRequest("keys.red", 2)], seed=1, keep_generated=True)
    assert more.ok and len(more.placed) == 2
    ids = [o.id for o in more.map.objects]
    assert set(first.placed) <= set(ids) and len(ids) == len(set(ids)) == 4
    assert set(more.placed).isdisjoint(first.placed)
    again = fill_map(first.map, CAT, [MapFillRequest("keys.red", 2)], seed=1)          # default: regenerate
    assert set(first.placed).isdisjoint({o.id for o in again.map.objects})        # the old layer was replaced
    assert len(again.map.objects) == 2


def _overlap_map() -> MapDef:
    # zone A (3 cells) and zone B (2 of the same cells): whether B still fits depends on where A's keys land
    a = Region(id="za", purpose="placement", rects=[Rect(x=1, y=6, w=3, h=1)])
    b = Region(id="zb", purpose="placement", rects=[Rect(x=1, y=6, w=2, h=1)])
    return _map(regions=[a, b])


def test_a_seed_dependent_refusal_offers_a_reroll_seed_that_really_succeeds():
    m = _overlap_map()
    reqs = [MapFillRequest("keys.all", 2, "za"), MapFillRequest("keys.red", 1, "zb")]
    refused = next(r for r in (fill_map(m, CAT, reqs, seed=s) for s in range(1, 200)) if not r.ok)
    seed = next(s for s in range(1, 200) if not fill_map(m, CAT, reqs, seed=s).ok)
    assert refused.map is m and refused.placeable == 2 and refused.requested == 3
    assert refused.reroll_seed is not None and seed < refused.reroll_seed <= seed + REROLL_TRIES
    again = fill_map(m, CAT, reqs, seed=refused.reroll_seed)
    assert again.ok and len(again.placed) == 3
    assert str(refused.reroll_seed) in refused.problems[-1]["message"]
