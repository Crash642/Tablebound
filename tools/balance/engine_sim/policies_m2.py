"""M2 'tactical' hero policy (stabilization study). Extends policies.py without changing it (R04 stays comparable).

Differences from ``cautious``:
* healing is recognised from the definitions: an ``OpHeal`` OR an ``apply_effect`` whose effect has
  ``heal > 0`` (healer prayer heals through ``effect.heal.std``); the most wounded ally in range is healed;
* focus fire: the target is the visible enemy in reach with the lowest HP (else the nearest);
* ranged heroes keep distance like ``kiting``;
* exploration and approach follow real BFS paths around walls (maze geometry), not Chebyshev distance;
* a badly wounded hero (<= 25% HP) with no heal disengages from adjacent enemies if it still can move.

Only state the hero may see is read (visible enemies, own party, own inventory/cooldowns); illegal picks are
rejected by the engine and counted by the runner.
"""

from __future__ import annotations

from app.game.catalog import AbilityDef, EffectDef, OpApplyEffect, OpHeal
from app.game.engine import legal_moves

from policies import _approach, _offensive_ability, aggressive, kiting
from sim import dist, heal_items, is_buff_ability, usable_abilities, visible_enemies, weapon_attack


_BFS: dict = {}


def _bfs_from(m, sources) -> dict:
    """Path distance (4-neighbour, walls only) from a set of source cells over the scene map."""
    key = (m.id, m.version, tuple(sorted(sources)))
    if key in _BFS:
        return _BFS[key]
    from collections import deque
    dist_ = {c: 0 for c in sources}
    q = deque(sources)
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= ny < m.grid.rows and 0 <= nx < m.grid.cols and m.blocked[ny][nx] == "." and (nx, ny) not in dist_:
                dist_[(nx, ny)] = dist_[(x, y)] + 1
                q.append((nx, ny))
    if len(_BFS) > 4000:
        _BFS.clear()
    _BFS[key] = dist_
    return dist_


def explore_bfs(pt, ctx, hero):
    """No enemy visible: walk along the real path toward the nearest reachable unexplored cell."""
    moves = legal_moves(pt, ctx, hero)
    if not moves:
        return {"type": "end_turn", "hero": hero}
    m = ctx.map_for(ctx.scene_def(pt.scene))
    ex = pt.scenes[pt.scene].explored
    fog = [(x, y) for y in range(m.grid.rows) for x in range(m.grid.cols)
           if m.blocked[y][x] == "." and ex[y][x] != "1"]
    if not fog:
        return {"type": "end_turn", "hero": hero}
    d = _bfs_from(m, fog)
    here = pt.characters[hero].pos.cell()
    best = min(moves, key=lambda c: (d.get(tuple(c), 10 ** 6), c))
    if d.get(tuple(best), 10 ** 6) >= d.get(tuple(here), 10 ** 6):
        return {"type": "end_turn", "hero": hero}
    return {"type": "move", "hero": hero, "x": best[0], "y": best[1]}


def approach_bfs(pt, ctx, hero, target, reach):
    """Move along the real path toward a cell within reach of the target (Chebyshev reach, walls by BFS)."""
    moves = legal_moves(pt, ctx, hero)
    if not moves:
        return None
    m = ctx.map_for(ctx.scene_def(pt.scene))
    tc = target.pos.cell()
    goal = [(x, y) for y in range(max(0, tc[1] - reach), min(m.grid.rows, tc[1] + reach + 1))
            for x in range(max(0, tc[0] - reach), min(m.grid.cols, tc[0] + reach + 1))
            if m.blocked[y][x] == "." and (x, y) != tuple(tc)]
    if not goal:
        return None
    d = _bfs_from(m, goal)
    here = pt.characters[hero].pos.cell()
    best = min(moves, key=lambda c: (d.get(tuple(c), 10 ** 6), c))
    if d.get(tuple(best), 10 ** 6) >= d.get(tuple(here), 10 ** 6):
        return None
    return {"type": "move", "hero": hero, "x": best[0], "y": best[1]}


def heals(ctx, d: AbilityDef) -> int:
    if d.attack is not None:
        return 0
    amt = 0
    for o in d.ops:
        if isinstance(o, OpHeal):
            amt += o.amount
        elif isinstance(o, OpApplyEffect):
            e = ctx.catalog.defs.get(o.effect)
            if isinstance(e, EffectDef):
                amt += e.effect.heal * max(1, e.effect.duration_turns if e.effect.mode == "periodic" else 1)
    return amt


def tactical(pt, ctx, hero, rng):
    ch = pt.characters[hero]
    party = [h for h in pt.hero_chars() if h.alive]
    wounded = sorted((h for h in party if h.hp <= h.max_hp // 2), key=lambda h: (h.hp / h.max_hp, h.id))
    # 1. heal
    if ch.hp <= ch.max_hp // 2:
        items = heal_items(ctx, ch)
        if items:
            return {"type": "use_item", "hero": hero, "item": items[0]}
    if wounded:
        for d in usable_abilities(ctx, ch):
            if heals(ctx, d) <= 0:
                continue
            if d.target == "self":
                if ch.hp <= ch.max_hp // 2:
                    return {"type": "use_ability", "hero": hero, "ability": d.id}
            elif d.target == "party":
                return {"type": "use_ability", "hero": hero, "ability": d.id}
            elif d.target in ("ally", "any_character"):
                for t in wounded:
                    if dist(ctx, ch.pos.cell(), t.pos.cell()) <= max(1, d.range):
                        return {"type": "use_ability", "hero": hero, "ability": d.id, "target": t.id}
    foes = visible_enemies(pt)
    if not foes:
        return explore_bfs(pt, ctx, hero)
    # 2. disengage when nearly dead
    here = ch.pos.cell()
    adjacent = [e for e in foes if dist(ctx, here, e.pos.cell()) <= 1]
    if ch.hp <= max(1, ch.max_hp // 4) and adjacent and pt.turn.movement_left > 0 and not heal_items(ctx, ch):
        moves = legal_moves(pt, ctx, hero)
        if moves:
            best = max(moves, key=lambda c: (min(dist(ctx, c, e.pos.cell()) for e in foes), -c[0], c[1]))
            if min(dist(ctx, best, e.pos.cell()) for e in foes) > 1:
                return {"type": "move", "hero": hero, "x": best[0], "y": best[1]}
    # 3. self buff before engaging
    if ch.temp_buff is None:
        for d in usable_abilities(ctx, ch):
            if is_buff_ability(d) and d.check is None and heals(ctx, d) == 0:
                return {"type": "use_ability", "hero": hero, "ability": d.id}
    atk = weapon_attack(ctx, ch)
    if atk.range > 1:
        in_rng = [e for e in foes if dist(ctx, here, e.pos.cell()) <= atk.range]
        if in_rng or adjacent:
            return kiting(pt, ctx, hero, rng)
        if pt.turn.movement_left > 0:
            tgt = min(foes, key=lambda e: (dist(ctx, here, e.pos.cell()), e.hp, e.id))
            mv = approach_bfs(pt, ctx, hero, tgt, atk.range)
            if mv:
                return mv
        return kiting(pt, ctx, hero, rng)
    # 4. focus fire: lowest-HP enemy in reach, else nearest
    in_reach = [e for e in foes if dist(ctx, here, e.pos.cell()) <= atk.range]
    target = min(in_reach, key=lambda e: (e.hp, e.id)) if in_reach else \
        min(foes, key=lambda e: (dist(ctx, here, e.pos.cell()), e.hp, e.id))
    ab = _offensive_ability(ctx, ch, target)
    if ab is not None:
        return {"type": "use_ability", "hero": hero, "ability": ab.id, "target": target.id}
    if in_reach:
        return {"type": "attack", "hero": hero, "target": target.id}
    if pt.turn.movement_left > 0:
        mv = approach_bfs(pt, ctx, hero, target, atk.range) or _approach(pt, ctx, hero, target, atk.range)
        if mv:
            return mv
    return {"type": "end_turn", "hero": hero}


POLICIES_M2 = {"tactical": tactical}
