"""Scene capacity from ACTUALLY accessible cells (master task §4.1 "Ёмкость", §7.2, S6).

Capacity is computed from the USABLE cells a hero can reach from the map's entry/spawn points over the
static mask (accessible minus entry/exit reserves minus mandatory paths), never from the image size or
the full grid; large areas scale sublinearly (``effective_area``, parameters in ``Ruleset.capacity``).
Separate budgets: containers, enemies, event triggers, rewards (``Ruleset.capacity.cells_per_*``).
A no-grid scene gets the manual cap of the ruleset and an explicit "geometry not verified" warning.

Also hosts the shared geometry primitives of the preparation modules (flood fill with the engine's
movement rule, entry reserves, effective placements of a scene).

Movement rule = ``app.game.grid``: ``ruleset.combat.adjacent`` neighbours; a diagonal step is refused
only when BOTH orthogonal cells are statically blocked (no corner cutting through two wall cells).
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable

from app.game import rules as rules_mod
from app.game.catalog import Catalog, Definition
from app.game.world import Issue, MapDef, Placement, Scene

Cell = tuple[int, int]
CATEGORIES: tuple[str, ...] = ("containers", "enemies", "event_triggers", "rewards")
REWARD_KINDS = ("item", "consumable", "weapon", "gear", "tool")

_ORTHO = ((0, -1), (1, 0), (0, 1), (-1, 0))
_DIAG = ((1, -1), (1, 1), (-1, 1), (-1, -1))


def adjacency(ruleset: rules_mod.Ruleset | None) -> str:
    return (ruleset or rules_mod.BUILTIN).combat.adjacent


def neighbours(c: Cell, adj: str) -> list[Cell]:
    steps = _ORTHO + _DIAG if adj == "chebyshev" else _ORTHO
    return [(c[0] + dx, c[1] + dy) for dx, dy in steps]


def static_free(m: MapDef, c: Cell) -> bool:
    return m.grid is not None and not m.is_blocked(c[0], c[1])


def flood(m: MapDef, starts: Iterable[Cell], adj: str = "chebyshev",
          blocked: Callable[[Cell], bool] | frozenset | set = frozenset()) -> set[Cell]:
    """Cells reachable from ``starts`` over the static mask, avoiding ``blocked`` cells (objects)."""
    if m.grid is None:
        return set()
    is_blocked = blocked if callable(blocked) else (lambda c, b=blocked: c in b)
    seen: set[Cell] = set()
    q: deque[Cell] = deque()
    for s in starts:
        if static_free(m, s) and not is_blocked(s) and s not in seen:
            seen.add(s)
            q.append(s)
    while q:
        cur = q.popleft()
        for n in neighbours(cur, adj):
            if n in seen or not static_free(m, n) or is_blocked(n):
                continue
            if adj == "chebyshev" and n[0] != cur[0] and n[1] != cur[1]:
                if not static_free(m, (n[0], cur[1])) and not static_free(m, (cur[0], n[1])):
                    continue
            seen.add(n)
            q.append(n)
    return seen


def shortest_path(m: MapDef, a: Cell, b: Cell, adj: str = "chebyshev",
                  blocked: frozenset | set = frozenset()) -> list[Cell] | None:
    """Deterministic BFS shortest path a->b inclusive, or None."""
    if m.grid is None or not static_free(m, a) or not static_free(m, b):
        return None
    prev: dict[Cell, Cell | None] = {a: None}
    q: deque[Cell] = deque([a])
    while q:
        cur = q.popleft()
        if cur == b:
            break
        for n in neighbours(cur, adj):
            if n in prev or not static_free(m, n) or (n in blocked and n != b):
                continue
            if adj == "chebyshev" and n[0] != cur[0] and n[1] != cur[1]:
                if not static_free(m, (n[0], cur[1])) and not static_free(m, (cur[0], n[1])):
                    continue
            prev[n] = cur
            q.append(n)
    if b not in prev:
        return None
    out = [b]
    while prev[out[-1]] is not None:
        out.append(prev[out[-1]])  # type: ignore[arg-type]
    return list(reversed(out))


def point_cells(m: MapDef, kinds: tuple[str, ...] = ("entry", "exit", "spawn")) -> list[Cell]:
    return [(p.cell.x, p.cell.y) for p in m.points if p.kind in kinds and p.cell is not None]


def entry_cells(m: MapDef) -> tuple[list[Cell], list[str]]:
    """Cells capacity/placement flood from: entry+spawn points, else exits, else every free cell."""
    cells = point_cells(m, ("entry", "spawn"))
    if cells:
        return cells, []
    cells = point_cells(m, ("exit",))
    if cells:
        return cells, ["map has no entry/spawn point: accessibility computed from its exit points"]
    if m.grid is None:
        return [], []
    free = [(x, y) for y in range(m.grid.rows) for x in range(m.grid.cols) if not m.is_blocked(x, y)]
    return free, ["map has no points: every free cell is treated as accessible (unverified)"]


def accessible_cells(m: MapDef, ruleset: rules_mod.Ruleset | None = None,
                     blocked: frozenset | set = frozenset()) -> tuple[set[Cell], list[str]]:
    starts, warns = entry_cells(m)
    return flood(m, starts, adjacency(ruleset), blocked), warns


def reserve_cells(m: MapDef, radius: int) -> set[Cell]:
    """Entry/exit/spawn reserve: cells within Chebyshev ``radius`` of a point (kept free for arrivals)."""
    out: set[Cell] = set()
    if m.grid is None:
        return out
    for (px, py) in point_cells(m):
        for y in range(py - radius, py + radius + 1):
            for x in range(px - radius, px + radius + 1):
                if 0 <= x < m.grid.cols and 0 <= y < m.grid.rows:
                    out.add((x, y))
    return out


def effective_placements(scene: Scene | None, m: MapDef | None) -> list[Placement]:
    """Map base objects, overridden by scene placements with the same id, then the extra scene placements.

    The map itself is never modified: a campaign-specific change of a base object is an override
    placement in ``scene.placements`` with the base object's id (ADR-0012 level 2 vs 3).
    """
    over = {p.id: p for p in (scene.placements if scene else [])}
    out: list[Placement] = []
    seen: set[str] = set()
    for o in (m.objects if m else []):
        out.append(over.get(o.id, o))
        seen.add(o.id)
    for p in (scene.placements if scene else []):
        if p.id not in seen:
            out.append(p)
            seen.add(p.id)
    return out


def category_of(d: Definition | None) -> str | None:
    """Budget category of a placed definition (decor/doors/keys are not budgeted)."""
    if d is None:
        return None
    if d.kind == "world_object":
        if d.subtype == "container":
            return "containers"
        return None
    if d.kind in ("enemy", "encounter"):
        return "enemies"
    if d.kind in REWARD_KINDS:
        return "rewards"
    return None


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


def effective_area(usable_cells: int, ruleset: rules_mod.Ruleset | None = None) -> float:
    """Sublinear area used for budgets: U below the knee, knee * (U / knee) ** exponent above it."""
    cap = (ruleset or rules_mod.BUILTIN).capacity
    u = max(0, usable_cells)
    if u <= cap.area_knee:
        return float(u)
    return cap.area_knee * (u / cap.area_knee) ** cap.area_exponent


@dataclass(frozen=True)
class Capacity:
    geometry_verified: bool
    total_cells: int            # grid cells (0 without a grid)
    free_cells: int             # not blocked by the mask
    accessible: int             # reachable from entries
    reserved: int               # accessible cells inside entry/exit reserves
    path: int                   # accessible mandatory-path cells (outside reserves)
    occupied: int               # accessible cells already holding a placement (outside reserve/path)
    usable: int                 # accessible - reserved - path - occupied: where new objects may go
    budgets: dict[str, int] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    effective_area: float = 0.0  # sublinear area the budgets are computed from


def compute_capacity(m: MapDef, ruleset: rules_mod.Ruleset | None = None, *,
                     occupied: Iterable[Cell] = (), path: Iterable[Cell] | None = None,
                     blocked: frozenset | set = frozenset(), manual_cap: int | None = None) -> Capacity:
    """Capacity of one map / scene from its USABLE accessible cells.

    U = accessible - entry/exit reserves - mandatory paths (``path``; default = shortest paths
    entry -> exits). A = effective_area(U) (sublinear above ``capacity.area_knee``).
    budget[c] = min(floor(A / cells_per_c), usable), usable = U - occupied (free slots right now).
    Occupied cells never shrink the budget itself (a scene's own objects are counted against it).
    No grid -> every budget = manual cap (default ``ruleset.capacity.no_grid_manual_cap``) and
    ``geometry_verified=False``.
    """
    rs = ruleset or rules_mod.BUILTIN
    cap = rs.capacity
    if m.grid is None:
        n = cap.no_grid_manual_cap if manual_cap is None else manual_cap
        return Capacity(False, 0, 0, 0, 0, 0, 0, 0, {c: n for c in CATEGORIES},
                        ("geometry not verified: no-grid scene uses the manual cap",))
    acc, warns = accessible_cells(m, rs, blocked)
    if path is None:
        path = mandatory_path_cells(m, (), rs)
    res = reserve_cells(m, cap.entry_reserve_radius) & acc
    pth = (set(path) & acc) - res
    occ = (set(occupied) & acc) - res - pth
    base = len(acc) - len(res) - len(pth)
    usable = base - len(occ)
    area = effective_area(base, rs)
    per = {"containers": cap.cells_per_container, "enemies": cap.cells_per_enemy,
           "event_triggers": cap.cells_per_event_trigger, "rewards": cap.cells_per_reward}
    budgets = {c: max(0, min(math.floor(area / per[c]), usable)) for c in CATEGORIES}
    if not acc:
        warns = warns + ["no accessible cell from the entry points"]
    return Capacity(True, m.grid.cols * m.grid.rows, m.free_cells(), len(acc), len(res), len(pth), len(occ),
                    usable, budgets, tuple(warns), round(area, 2))


def scene_usage(scene: Scene, m: MapDef | None, catalog: Catalog) -> dict[str, int]:
    """How much of each budget a scene already uses (placements, container contents, triggers)."""
    use = {c: 0 for c in CATEGORIES}
    for p in effective_placements(scene, m):
        d = catalog.defs.get(p.ref)
        c = category_of(d)
        if c:
            use[c] += 1
        use["rewards"] += len(p.contents)
    use["event_triggers"] += len(scene.triggers)
    return use


def check_scene_capacity(scene: Scene, m: MapDef | None, catalog: Catalog,
                         ruleset: rules_mod.Ruleset | None = None) -> list[Issue]:
    """WARNING per exceeded budget (ERROR is reserved for proven dead ends; the author may exceed knowingly)."""
    if m is None:
        return []
    capy = compute_capacity(m, ruleset)   # budgets of the empty map: own placements must not shrink them
    out: list[Issue] = []
    use = scene_usage(scene, m, catalog)
    for c in CATEGORIES:
        if use[c] > capy.budgets[c]:
            out.append(Issue(level="warning", code="capacity_exceeded", scene=scene.id,
                             message=f"{c}: {use[c]} placed, budget {capy.budgets[c]} for {capy.accessible} accessible cells"
                                     + ("" if capy.geometry_verified else " (geometry not verified)")))
    if not capy.geometry_verified:
        out.append(Issue(level="warning", code="geometry_not_verified", scene=scene.id,
                         message="no-grid scene: capacity uses the manual cap, placement geometry is not verified"))
    return out


def _cells(ps: Iterable[Placement]) -> set[Cell]:
    return {(p.cell.x, p.cell.y) for p in ps if p.cell is not None}
