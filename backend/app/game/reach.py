"""Can two sides of a fight ever affect each other? (audit F08 — one rule for the publish validator and the engine)

A fight is REAL when some living hostile and some living hero can, now or after legal moves, attack one another:

* "possibly reachable" cells of a side = a flood over the static mask with the engine's movement rule (adjacency of
  the ruleset, no diagonal across a wall corner) from the side's cells. Characters never block (they move, fall,
  flee). A world object blocks only when it blocks in its current state AND can never stop blocking: an object that
  has a non-blocking state reachable by one of its interactions (a door that opens, a grate that is forced) or that
  can be taken away (portable) is treated as passable — geometry the players can change counts as changeable;
* a side reaches the other when the two floods meet (they can walk into melee), or when a cell of one flood lies
  within the side's longest legal range of a cell of the other. Ranges are pure grid distances: the engine has no
  line of sight (``app.game.grid``), so a ranged attack over a wall is legal and keeps the fight real.

Hero range = the longest of: unarmed (1), every weapon the hero carries or wears (it can be equipped), every active
ability that attacks or targets an enemy, every consumable it carries that attacks or targets an enemy. Hostile
range = its attacks and its offensive abilities. When either side reaches the other the fight is real; only a
fight where NEITHER can ever reach the other is a stand-off (the engine then does not hold the party in combat).
"""

from __future__ import annotations

from collections import deque
from typing import Any, Callable, Iterable

from app.game.catalog import (AbilityDef, Catalog, ConsumableDef, EnemyDef, GroupDef, NpcDef, WeaponDef,
                              WorldObjectDef)

Cell = tuple[int, int]

_ORTHO = ((0, -1), (1, 0), (0, 1), (-1, 0))
_DIAG = ((1, -1), (1, 1), (-1, 1), (-1, -1))
_OFFENSIVE_TARGETS = ("enemy", "any_character")


def _steps(adjacency: str) -> tuple[tuple[int, int], ...]:
    return _ORTHO + _DIAG if adjacency == "chebyshev" else _ORTHO


def may_stop_blocking(d: WorldObjectDef, state: str | None, can: Callable[[Any], bool] | None = None) -> bool:
    """True when the object does not block now or can be made not to block (it can be carried away, or a
    non-blocking state is reachable through its interactions).

    ``can`` (F16, re-audit of 5b9ff77): whether an interaction's requirements can be met (its key group, its
    ``has_item`` condition, a required tool). With it, only a chain of possible interactions from the CURRENT state
    counts — a door only an absent key unlocks stays a wall. Without it, the older permissive rule (any interaction
    to a non-blocking state)."""
    cur = state or d.initial_state
    if not d.blocks_movement.get(cur, False):
        return True
    if d.portable:
        return True
    if can is None:
        return any(it.to_state is not None and not d.blocks_movement.get(it.to_state, False) for it in d.interactions)
    seen, todo = {cur}, [cur]
    while todo:
        st = todo.pop()
        for it in d.interactions:
            if (it.from_states and st not in it.from_states) or it.to_state is None or it.to_state in seen:
                continue
            if not can(it):
                continue
            if not d.blocks_movement.get(it.to_state, False):
                return True
            seen.add(it.to_state)
            todo.append(it.to_state)
    return False


def interaction_possible(it: Any, items: set[str], catalog: Catalog, group: str | None) -> bool:
    """F16: can an interaction be performed by someone holding ``items``? Its key group (``group``: the
    placement override already resolved), its ``has_item`` / ``has_item_in_group`` condition and a required tool
    must be covered; checks, stats, flags and quests count as possible (undecided facts)."""
    def any_of(gid: str | None) -> bool:
        if not gid or not isinstance(catalog.defs.get(gid), GroupDef):
            return False
        return any(m in items for m in catalog.group_members(gid))

    if group and not any_of(group):
        return False
    c = it.condition
    if c.has_item and c.has_item not in items:
        return False
    if c.has_item_in_group and not any_of(c.has_item_in_group):
        return False
    ck = it.check
    return not (ck is not None and ck.tool_required and ck.tool_group and not any_of(ck.tool_group))


def flood(cols: int, rows: int, mask: list[str], adjacency: str, starts: Iterable[Cell],
          solid: Callable[[Cell], bool] = lambda c: False) -> set[Cell]:
    """Cells reachable from ``starts`` over the mask; ``solid`` cells (objects that block for good) are walls too.
    A start cell is always included (a character stands there)."""
    def free(c: Cell) -> bool:
        return 0 <= c[0] < cols and 0 <= c[1] < rows and mask[c[1]][c[0]] != "#"

    seen: set[Cell] = set()
    q: deque[Cell] = deque()
    for s in starts:
        if s not in seen and 0 <= s[0] < cols and 0 <= s[1] < rows:
            seen.add(s)
            q.append(s)
    while q:
        cur = q.popleft()
        for dx, dy in _steps(adjacency):
            n = (cur[0] + dx, cur[1] + dy)
            if n in seen or not free(n) or solid(n):
                continue
            if dx and dy and not free((n[0], cur[1])) and not free((cur[0], n[1])):
                continue                    # the movement rule: no diagonal through two blocked orthogonal cells
            seen.add(n)
            q.append(n)
    return seen


def within(cols: int, rows: int, adjacency: str, a: set[Cell], b: set[Cell], rng: int) -> bool:
    """Is some cell of ``b`` at grid distance <= ``rng`` from some cell of ``a`` (overlap = distance 0)?
    A breadth-first dilation of ``a`` over the whole grid ignoring walls: 8 neighbours give the chebyshev distance,
    4 the manhattan one — exactly ``grid.distance`` of the ruleset."""
    if not a or not b:
        return False
    if a & b:
        return True
    depth = {c: 0 for c in a}
    q: deque[Cell] = deque(a)
    while q:
        cur = q.popleft()
        d = depth[cur]
        if d >= rng:
            continue
        for dx, dy in _steps(adjacency):
            n = (cur[0] + dx, cur[1] + dy)
            if n in depth or not (0 <= n[0] < cols and 0 <= n[1] < rows):
                continue
            if n in b:
                return True
            depth[n] = d + 1
            q.append(n)
    return False


def sides_meet(cols: int, rows: int, adjacency: str, heroes: set[Cell], hero_range: int, foes: set[Cell],
               foe_range: int) -> bool:
    """The fight is real: the floods meet, or one side can strike the other from its own possible cells."""
    if heroes & foes:
        return True
    return (within(cols, rows, adjacency, heroes, foes, max(1, hero_range))
            or within(cols, rows, adjacency, foes, heroes, max(1, foe_range)))


# ------------------------------------------------------------------ ranges

def _ability_range(d: AbilityDef) -> int:
    if d.passive:
        return 0
    if d.attack is not None:
        return d.attack.range
    if d.target in _OFFENSIVE_TARGETS:
        return max(1, d.range)
    return 0


def _consumable_range(d: ConsumableDef) -> int:
    if d.attack is not None:
        return d.attack.range
    if d.target in _OFFENSIVE_TARGETS:
        return max(1, d.range)
    return 0


def item_range(catalog: Catalog, ref: str) -> int:
    """The longest legal strike a definition gives its holder (weapon, ability, offensive consumable), else 0."""
    d = catalog.defs.get(ref)
    if isinstance(d, WeaponDef):
        return d.attack.range
    if isinstance(d, AbilityDef):
        return _ability_range(d)
    if isinstance(d, ConsumableDef):
        return _consumable_range(d)
    return 0


def foe_range(catalog: Catalog, ref: str, abilities: Iterable[str] = ()) -> int:
    """A hostile character's longest strike: its body attacks and offensive abilities (0 = it cannot attack)."""
    d = catalog.defs.get(ref)
    best = 0
    if isinstance(d, (EnemyDef, NpcDef)) and d.body is not None:
        best = max([a.range for a in d.body.attacks] + [0])
        abilities = list(abilities) or list(d.body.abilities)
    for ab in abilities:
        best = max(best, item_range(catalog, ab))
    return best


def refs_range(catalog: Catalog, refs: Iterable[str], unarmed: int = 1) -> int:
    return max([unarmed] + [item_range(catalog, r) for r in refs])
