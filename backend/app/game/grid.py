"""Grid geometry for the rules-v2 engine (pure functions, no state mutation).

Adjacency follows ``ruleset.combat.adjacent``: ``chebyshev`` (8 neighbours, distance =
max(|dx|,|dy|)) or ``orthogonal`` (4 neighbours, distance = |dx|+|dy|). Paths are
breadth-first with a fixed neighbour order so ties always resolve the same way.
Line of sight is not modelled yet (documented limitation): ranges are pure distances.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Iterable, Literal

Cell = tuple[int, int]
Adjacency = Literal["orthogonal", "chebyshev"]

_ORTHO = ((0, -1), (1, 0), (0, 1), (-1, 0))
_DIAG = ((1, -1), (1, 1), (-1, 1), (-1, -1))


def distance(a: Cell, b: Cell, adjacency: Adjacency) -> int:
    dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
    return max(dx, dy) if adjacency == "chebyshev" else dx + dy


def neighbours(c: Cell, adjacency: Adjacency) -> list[Cell]:
    steps = _ORTHO + _DIAG if adjacency == "chebyshev" else _ORTHO
    return [(c[0] + dx, c[1] + dy) for dx, dy in steps]


@dataclass
class Space:
    """A snapshot of what blocks movement on one scene."""
    cols: int
    rows: int
    mask: list[str]                               # '#' = blocked
    adjacency: Adjacency
    blocked_objects: set[Cell] = field(default_factory=set)   # doors closed, obstacles...
    occupied: set[Cell] = field(default_factory=set)          # living characters (except the mover)
    avoid: set[Cell] = field(default_factory=set)             # known traps: avoided unless no other path

    def inside(self, c: Cell) -> bool:
        return 0 <= c[0] < self.cols and 0 <= c[1] < self.rows

    def static_free(self, c: Cell) -> bool:
        return self.inside(c) and self.mask[c[1]][c[0]] != "#"

    def passable(self, c: Cell) -> bool:
        return self.static_free(c) and c not in self.blocked_objects and c not in self.occupied

    def cells_within(self, c: Cell, radius: int) -> list[Cell]:
        out = []
        for y in range(max(0, c[1] - radius), min(self.rows, c[1] + radius + 1)):
            for x in range(max(0, c[0] - radius), min(self.cols, c[0] + radius + 1)):
                if distance(c, (x, y), "chebyshev") <= radius:
                    out.append((x, y))
        return out


def _bfs(space: Space, start: Cell, max_steps: int, avoid: set[Cell]) -> dict[Cell, Cell | None]:
    prev: dict[Cell, Cell | None] = {start: None}
    depth = {start: 0}
    q = deque([start])
    while q:
        cur = q.popleft()
        if depth[cur] >= max_steps:
            continue
        for n in neighbours(cur, space.adjacency):
            if n in prev or not space.passable(n):
                continue
            if not corner_ok(space, cur, n):
                continue          # no diagonal corner cutting through two blocked orthogonal cells
            prev[n] = cur
            depth[n] = depth[cur] + 1
            if n in avoid:
                continue          # may end on a known trap, never route through it
            q.append(n)
    return prev


def corner_ok(space: Space, a: Cell, b: Cell) -> bool:
    """A diagonal step a->b may not cut a corner between two blocked orthogonal cells (same rule as movement)."""
    if space.adjacency != "chebyshev" or a[0] == b[0] or a[1] == b[1]:
        return True
    return space.static_free((b[0], a[1])) or space.static_free((a[0], b[1]))


def at_point(space: Space, hero: Cell, point: Cell) -> bool:
    """Audit-2 P3: a hero stands in the reachable area of a map point (an exit): on the point, or one legal step
    from it — adjacent by the ruleset's adjacency and, diagonally, not across a wall corner (the movement rule).
    Other characters never block a gathering; a point drawn on a wall or a door is reached the same way."""
    if hero == point:
        return True
    if distance(hero, point, space.adjacency) > 1:
        return False
    return corner_ok(space, hero, point)


def reachable(space: Space, start: Cell, max_steps: int) -> list[Cell]:
    """Cells a mover at ``start`` can end on with ``max_steps`` (start excluded), sorted."""
    if max_steps <= 0:
        return []
    prev = _bfs(space, start, max_steps, set())
    return sorted(c for c in prev if c != start)


def distances_to(space: Space, goals: Iterable[Cell]) -> dict[Cell, int]:
    """Steps from every cell that can reach one of ``goals`` (no step limit): a breadth-first field grown from the
    goals over passable cells with the movement rules. Steps are symmetric (adjacency and the corner rule are), so
    ``field[c]`` is the length of the shortest walk from ``c`` to the nearest goal (the cells to end on)."""
    field: dict[Cell, int] = {}
    q: deque[Cell] = deque()
    for g in goals:
        if g not in field and space.inside(g):
            field[g] = 0
            q.append(g)
    while q:
        cur = q.popleft()
        for n in neighbours(cur, space.adjacency):
            if n in field or not space.passable(n) or not corner_ok(space, cur, n):
                continue
            field[n] = field[cur] + 1
            q.append(n)
    return field


def find_path(space: Space, start: Cell, goal: Cell, max_steps: int) -> list[Cell] | None:
    """Shortest legal path (excluding start, including goal) within ``max_steps``; prefers avoiding known traps."""
    if goal == start or max_steps <= 0 or not space.passable(goal):
        return None
    for avoid in (space.avoid - {goal}, set()):
        prev = _bfs(space, start, max_steps, avoid)
        if goal in prev:
            path = [goal]
            while prev[path[-1]] is not None and prev[path[-1]] != start:
                path.append(prev[path[-1]])  # type: ignore[arg-type]
            return list(reversed(path))
    return None


def free_cells_near(space: Space, origin: Cell, count: int, taken: Iterable[Cell] = ()) -> list[Cell]:
    """Up to ``count`` passable cells nearest to ``origin`` (origin first if free), deterministic order."""
    taken_set = set(taken)
    out: list[Cell] = []
    seen = {origin}
    q = deque([origin])
    while q and len(out) < count:
        cur = q.popleft()
        if space.passable(cur) and cur not in taken_set:
            out.append(cur)
        for n in neighbours(cur, "chebyshev"):
            if n not in seen and space.static_free(n):
                seen.add(n)
                q.append(n)
    return out
