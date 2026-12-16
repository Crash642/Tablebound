"""Seeded placement on a prepared map (master task §4.1, M04, S6).

A cell is eligible when it is: inside the grid, free in the static mask, accessible from the entry
points, not occupied by another placement, outside the entry/exit/spawn reserve, not on a mandatory
path (shortest paths entry -> exits/targets) and inside the desired region when one applies.
Desired region: an explicit ``region`` id, else every ``placement`` region listing the request's kind,
subtype or group. When it cannot be honoured the request is REFUSED with counted reasons; it is only
placed elsewhere when the caller explicitly allows it (``allow_outside_region``) and then a note says so.
A movement-blocking object is additionally refused where it would cut off accessible cells or targets.
Same inputs + seed -> same cells.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Iterable

from app.game import rules as rules_mod
from app.game.capacity import (
    Cell,
    accessible_cells,
    adjacency,
    entry_cells,
    flood,
    point_cells,
    reserve_cells,
    shortest_path,
    static_free,
)
from app.game.world import MapDef, Placement


@dataclass(frozen=True)
class PlaceRequest:
    ref: str
    kinds: tuple[str, ...] = ()        # definition kind / subtype used to match desired regions
    groups: tuple[str, ...] = ()       # group ids used to match desired regions
    region: str | None = None          # explicit desired region id (must be honoured)
    blocking: bool = False             # the object blocks movement in its initial state
    allow_outside_region: bool = False


@dataclass(frozen=True)
class Refusal:
    index: int
    ref: str
    code: str                          # no_grid | region_unknown | region_full | no_cell
    message: str
    counts: dict = field(default_factory=dict, hash=False, compare=False)


@dataclass
class PlaceOutcome:
    cells: list[Cell | None]           # per request; None = refused (or no-grid map)
    refusals: list[Refusal] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def occupied_cells(placements: Iterable[Placement]) -> set[Cell]:
    return {(p.cell.x, p.cell.y) for p in placements if p.cell is not None}


def mandatory_path_cells(m: MapDef, targets: Iterable[Cell] = (), ruleset: rules_mod.Ruleset | None = None) -> set[Cell]:
    """Union of shortest paths from every entry/spawn point to every exit point and every target cell."""
    if m.grid is None:
        return set()
    adj = adjacency(ruleset)
    starts, _ = entry_cells(m)
    starts = starts[:8]                         # many synthetic "free cell" starts: keep it cheap
    goals = point_cells(m, ("exit",)) + list(targets)
    out: set[Cell] = set()
    for s in starts:
        for g in goals:
            if g == s:
                continue
            p = shortest_path(m, s, g, adj)
            if p:
                out.update(p)
    return out


def region_cells(m: MapDef, region_ids: Iterable[str]) -> set[Cell]:
    ids = set(region_ids)
    out: set[Cell] = set()
    for r in m.regions:
        if r.id in ids:
            for rect in r.rects:
                out.update(rect.cells())
    return out


def desired_regions(m: MapDef, req: PlaceRequest) -> tuple[list[str], str | None]:
    """Region ids that apply to the request, plus an error code when an explicit region is unknown."""
    if req.region is not None:
        if not any(r.id == req.region for r in m.regions):
            return [], "region_unknown"
        return [req.region], None
    keys = set(req.kinds)
    groups = set(req.groups)
    ids = [r.id for r in m.regions if r.purpose == "placement" and (keys & set(r.kinds) or groups & set(r.groups))]
    return ids, None


def place(m: MapDef, requests: list[PlaceRequest], *, existing: Iterable[Placement] = (), seed: int | str = 0,
          ruleset: rules_mod.Ruleset | None = None, targets: Iterable[Cell] = (), within: set[Cell] | None = None,
          forbid: Iterable[Cell] = (), salt: str = "") -> PlaceOutcome:
    """Choose a cell for every request (in order; earlier choices occupy their cells).

    ``targets`` — cells that must stay reachable (keys, doors, transition points) and whose paths are
    mandatory; ``within`` — optional extra restriction (e.g. the region reachable before a door);
    ``forbid`` — extra cells never used. Deterministic for the same inputs and seed.
    """
    rs = ruleset or rules_mod.BUILTIN
    if m.grid is None:
        return PlaceOutcome([None] * len(requests), [],
                            ["no-grid map: objects are placed without cells (geometry not verified)"])
    adj = adjacency(rs)
    targets = list(targets)
    occupied = occupied_cells(existing) | set(forbid)
    acc, notes = accessible_cells(m, rs)
    reserve = reserve_cells(m, rs.capacity.entry_reserve_radius)
    path = mandatory_path_cells(m, targets, rs)
    blocking_now: set[Cell] = set()
    rng = random.Random(f"place:{m.id}:{m.version}:{seed}:{salt}")
    base = sorted(acc)
    out = PlaceOutcome([], [], list(notes))
    for i, req in enumerate(requests):
        regions, err = desired_regions(m, req)
        if err:
            out.cells.append(None)
            out.refusals.append(Refusal(i, req.ref, err, f"desired region '{req.region}' does not exist on map {m.id}"))
            continue
        pool = base
        reasons: dict[str, int] = {}
        if regions:
            rc = region_cells(m, regions)
            reasons = _count(m, rc, acc, occupied, reserve, path, within)
            pool = sorted(rc)
        cands = [c for c in pool if c in acc and c not in occupied and c not in reserve and c not in path
                 and (within is None or c in within)]
        if not cands and regions and req.allow_outside_region:
            out.notes.append(f"request {i} ({req.ref}): desired region {regions} has no eligible cell "
                             f"({_fmt(reasons)}); placed outside it as explicitly allowed")
            cands = [c for c in base if c not in occupied and c not in reserve and c not in path
                     and (within is None or c in within)]
            regions = []
        rng.shuffle(cands)
        chosen: Cell | None = None
        for c in cands:
            if req.blocking and not _keeps_access(m, adj, c, acc, blocking_now, targets):
                continue
            chosen = c
            break
        if chosen is None:
            out.cells.append(None)
            if regions:
                out.refusals.append(Refusal(i, req.ref, "region_full",
                                            f"{req.ref}: desired region {', '.join(regions)} has no eligible cell ({_fmt(reasons)})",
                                            reasons))
            else:
                reasons = _count(m, set(base), acc, occupied, reserve, path, within)
                out.refusals.append(Refusal(i, req.ref, "no_cell",
                                            f"{req.ref}: no eligible accessible cell left ({_fmt(reasons)})", reasons))
            continue
        out.cells.append(chosen)
        occupied.add(chosen)
        if req.blocking:
            blocking_now.add(chosen)
    return out


def _keeps_access(m: MapDef, adj: str, c: Cell, acc: set[Cell], blocking_now: set[Cell], targets: list[Cell]) -> bool:
    starts, _ = entry_cells(m)
    after = flood(m, starts, adj, blocking_now | {c})
    if len(after) < len(acc) - len(blocking_now) - 1:
        return False
    return all(t in after or not static_free(m, t) for t in targets if t != c)


def _count(m: MapDef, cells: set[Cell], acc: set[Cell], occupied: set[Cell], reserve: set[Cell], path: set[Cell],
           within: set[Cell] | None) -> dict[str, int]:
    r = {"cells": len(cells), "wall": 0, "inaccessible": 0, "occupied": 0, "entry_reserve": 0,
         "mandatory_path": 0, "outside_allowed_area": 0, "eligible": 0}
    for c in cells:
        if not static_free(m, c):
            r["wall"] += 1
        elif c not in acc:
            r["inaccessible"] += 1
        elif c in occupied:
            r["occupied"] += 1
        elif c in reserve:
            r["entry_reserve"] += 1
        elif c in path:
            r["mandatory_path"] += 1
        elif within is not None and c not in within:
            r["outside_allowed_area"] += 1
        else:
            r["eligible"] += 1
    return r


def _fmt(r: dict[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in r.items() if v)
