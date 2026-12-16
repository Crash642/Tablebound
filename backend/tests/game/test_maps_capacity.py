"""Capacity from accessible cells, seeded placement and procedural test maps (M01, M04, S6)."""

from __future__ import annotations

import pytest

from app.game import rules
from app.game.capacity import accessible_cells, compute_capacity, flood, reserve_cells
from app.game.placement import PlaceRequest, mandatory_path_cells, place
from app.game.testmaps import SHAPES, rooms_chain
from app.game.world import MapDef, Point

from .maps_factory import ascii_map, pl, region

RS = rules.BUILTIN


def test_same_total_area_different_accessibility_gives_different_capacity():
    # Both maps: 10x10 grid, same number of free cells (42). In the second one 30 of them are an
    # enclosed pocket that no entry reaches.
    open_rows = ["##########"] + ["#E" + "." * 6 + "##"] * 6 + ["##########"] * 3
    pocket_rows = (["##########"] + ["#E" + "." * 3 + "#####"] * 3 + ["##########"]
                   + ["##" + "." * 6 + "##"] * 5)
    a, _ = ascii_map("m.open", open_rows)
    b, _ = ascii_map("m.pocket", pocket_rows)
    assert a.grid.cols * a.grid.rows == b.grid.cols * b.grid.rows
    assert a.free_cells() == b.free_cells() == 42
    ca, cb = compute_capacity(a, RS), compute_capacity(b, RS)
    assert ca.accessible == 42 and cb.accessible == 12
    assert ca.budgets != cb.budgets
    assert ca.budgets["enemies"] > cb.budgets["enemies"]
    assert ca.usable > cb.usable


def test_budgets_use_usable_cells_and_scale_sublinearly():
    from app.game.capacity import effective_area
    knee, exp = RS.capacity.area_knee, RS.capacity.area_exponent
    assert effective_area(knee, RS) == knee
    assert effective_area(4 * knee, RS) == pytest.approx(knee * 4 ** exp)
    hall = SHAPES["large_hall"](0)
    c = compute_capacity(hall, RS)
    base = c.accessible - c.reserved - c.path
    assert c.effective_area < base
    assert c.budgets["enemies"] < base // RS.capacity.cells_per_enemy          # below the linear budget
    linear = RS.model_copy(update={"capacity": RS.capacity.model_copy(update={"area_exponent": 1.0})})
    assert compute_capacity(hall, linear).budgets["enemies"] == base // RS.capacity.cells_per_enemy
    # corridors: mandatory paths take a large share of the accessible cells -> lower budget than an open
    # field with about the same accessible area
    corr, field = SHAPES["corridors"](0), SHAPES["open_field"](0)
    cc, cf = compute_capacity(corr, RS), compute_capacity(field, RS)
    assert abs(cc.accessible - cf.accessible) < 0.1 * cf.accessible
    assert cc.path > cf.path and cc.budgets["enemies"] < cf.budgets["enemies"]


def test_no_grid_fallback_is_manual_cap_and_says_geometry_not_verified():
    m = MapDef(id="m.ng", name="Tavern", points=[Point(id="entry", kind="entry")])
    c = compute_capacity(m, RS)
    assert not c.geometry_verified
    assert set(c.budgets.values()) == {RS.capacity.no_grid_manual_cap}
    assert any("geometry not verified" in w for w in c.warnings)
    assert compute_capacity(m, RS, manual_cap=2).budgets["enemies"] == 2


def test_reserve_and_path_reduce_usable_cells():
    m, _ = ascii_map("m.r", ["########", "#E....X#", "#......#", "########"])
    c = compute_capacity(m, RS, path=mandatory_path_cells(m, ruleset=RS))
    assert c.accessible == 12
    assert c.reserved == len(reserve_cells(m, RS.capacity.entry_reserve_radius) & accessible_cells(m, RS)[0])
    assert c.usable == c.accessible - c.reserved - c.path - c.occupied
    assert c.path > 0


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.parametrize("seed", range(4))
def test_testmaps_are_deterministic_and_connected(shape, seed):
    m1, m2 = SHAPES[shape](seed), SHAPES[shape](seed)
    assert m1.model_dump() == m2.model_dump()
    acc, _ = accessible_cells(m1, RS)
    exits = [(p.cell.x, p.cell.y) for p in m1.points if p.kind == "exit"]
    assert exits and all(e in acc for e in exits)


def _check_cells(m, out, existing, targets=()):
    acc, _ = accessible_cells(m, RS)
    res = reserve_cells(m, RS.capacity.entry_reserve_radius)
    path = mandatory_path_cells(m, targets, RS)
    occ = {(p.cell.x, p.cell.y) for p in existing}
    chosen = [c for c in out.cells if c is not None]
    assert len(chosen) == len(set(chosen))
    for c in chosen:
        assert not m.is_blocked(*c), "wall"
        assert c in acc, "inaccessible"
        assert c not in occ, "occupied"
        assert c not in res, "entry reserve"
        assert c not in path, "mandatory path"


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.parametrize("seed", range(3))
def test_placement_never_in_wall_occupied_reserve_or_path(shape, seed):
    m = SHAPES[shape](seed)
    acc = sorted(accessible_cells(m, RS)[0])
    existing = [pl(f"o{i}", "coin.pouch", acc[len(acc) // 2 + i]) for i in range(3)]
    reqs = [PlaceRequest(ref="potion.small", kinds=("consumable",)) for _ in range(25)]
    out = place(m, reqs, existing=existing, seed=seed, ruleset=RS)
    _check_cells(m, out, existing)
    for r in out.refusals:
        assert r.code == "no_cell" and "eligible" in r.counts
    again = place(m, reqs, existing=existing, seed=seed, ruleset=RS)
    assert again.cells == out.cells


def test_desired_region_is_honoured():
    m, _ = ascii_map("m.d", ["##########", "#E.......#", "#........#", "#.......X#", "##########"],
                     regions=[region("chests", 6, 1, 2, 2, kinds=["container"])])
    out = place(m, [PlaceRequest(ref="chest.supplies", kinds=("world_object", "container")) for _ in range(3)],
                seed=1, ruleset=RS)
    placed = [c for c in out.cells if c]
    assert placed and all(6 <= x <= 7 and 1 <= y <= 2 for x, y in placed)
    # the region holds 4 cells, the path/exit reserve take some: the rest is an explicit refusal, never elsewhere
    for r in out.refusals:
        assert r.code == "region_full" and "chests" in r.message


def test_desired_region_impossible_is_explained_and_fallback_only_when_allowed():
    m, _ = ascii_map("m.d2", ["#######", "#E...X#", "###.###", "#######"],
                     regions=[region("bad", 0, 3, 7, 1, kinds=["container"])])
    req = PlaceRequest(ref="chest.supplies", kinds=("container",))
    out = place(m, [req], seed=0, ruleset=RS)
    assert out.cells == [None]
    assert out.refusals[0].code == "region_full" and out.refusals[0].counts["wall"] == 7
    out2 = place(m, [PlaceRequest(ref="chest.supplies", kinds=("container",), allow_outside_region=True)], seed=0, ruleset=RS)
    assert out2.cells[0] is not None and any("explicitly allowed" in n for n in out2.notes)
    out3 = place(m, [PlaceRequest(ref="x", region="nope")], seed=0, ruleset=RS)
    assert out3.refusals[0].code == "region_unknown"


def test_blocking_object_never_cuts_the_map():
    m, doorways = rooms_chain(seed=3, rooms=3)
    reqs = [PlaceRequest(ref="rubble.heap", blocking=True) for _ in range(12)]
    out = place(m, reqs, seed=5, ruleset=RS)
    blocked = {c for c in out.cells if c}
    acc0, _ = accessible_cells(m, RS)
    after = flood(m, [(p.cell.x, p.cell.y) for p in m.points if p.kind == "entry"], RS.combat.adjacent, blocked)
    assert len(after) == len(acc0) - len(blocked)
    assert not (blocked & set(doorways))


def test_no_grid_map_places_without_cells():
    m = MapDef(id="m.ng", name="Tavern")
    out = place(m, [PlaceRequest(ref="x")], seed=0)
    assert out.cells == [None] and not out.refusals and out.notes
