"""Hero strategies for real-engine series. Each returns ONE command dict for the active hero.

Policies only read state the hero is allowed to see (visible enemies, own inventory) and
use the engine's own legal-move query; illegal picks are simply rejected by the engine
(the runner then ends the turn and counts the rejection).

* aggressive — melee/weapon focus on the nearest visible enemy, offensive ability when ready.
* kiting     — ranged heroes keep distance (step away when an enemy is adjacent, shoot);
               melee-only heroes fall back to aggressive.
* cautious   — heal first (potion / heal ability at <= 50% HP, ally heal <= 50%), self-buff
               before engaging, then aggressive.
* random     — a uniformly random legal-looking action (attack / move / item / ability / end).
"""

from __future__ import annotations

import random

from app.game.engine import legal_moves

from sim import (dist, heal_items, is_buff_ability, is_heal_ability, usable_abilities, visible_enemies,
                 weapon_attack)


def _explore(pt, ctx, hero):
    """No enemy visible: head for the nearest unexplored free cell (fog frontier), then end the turn."""
    moves = legal_moves(pt, ctx, hero)
    if not moves:
        return {"type": "end_turn", "hero": hero}
    m = ctx.map_for(ctx.scene_def(pt.scene))
    ex = pt.scenes[pt.scene].explored
    fog = [(x, y) for y in range(m.grid.rows) for x in range(m.grid.cols)
           if m.blocked[y][x] == "." and ex[y][x] != "1"]
    if not fog:
        return {"type": "end_turn", "hero": hero}
    here = pt.characters[hero].pos.cell()
    def d2f(c):
        return min(dist(ctx, c, f) for f in fog)
    best = min(moves, key=lambda c: (d2f(c), c))
    if d2f(best) >= d2f(here):
        return {"type": "end_turn", "hero": hero}
    return {"type": "move", "hero": hero, "x": best[0], "y": best[1]}


def _approach(pt, ctx, hero, target, reach):
    moves = legal_moves(pt, ctx, hero)
    here = pt.characters[hero].pos.cell()
    tc = target.pos.cell()
    best = min(moves, key=lambda c: (max(dist(ctx, c, tc), reach) - reach, dist(ctx, c, tc) < reach,
                                     dist(ctx, c, here), c), default=None)
    if best is None or dist(ctx, best, tc) >= dist(ctx, here, tc):
        return None
    return {"type": "move", "hero": hero, "x": best[0], "y": best[1]}


def _offensive_ability(ctx, ch, target):
    """A ready attack ability in range that is expected to beat the weapon (damage + accuracy, on-hit effects)."""
    w = weapon_attack(ctx, ch)
    in_w = dist(ctx, ch.pos.cell(), target.pos.cell()) <= w.range
    base = (w.damage + w.accuracy) if in_w else -99
    best, score = None, base
    for d in usable_abilities(ctx, ch):
        if d.attack is not None and dist(ctx, ch.pos.cell(), target.pos.cell()) <= d.attack.range:
            sc = d.attack.damage + d.attack.accuracy + 2 * len(d.attack.on_hit) + 2 * len(d.ops)
            if sc > score:
                best, score = d, sc
    return best


def aggressive(pt, ctx, hero, rng):
    ch = pt.characters[hero]
    foes = visible_enemies(pt)
    if not foes:
        return _explore(pt, ctx, hero)
    target = min(foes, key=lambda e: (dist(ctx, ch.pos.cell(), e.pos.cell()), e.hp, e.id))
    atk = weapon_attack(ctx, ch)
    ab = _offensive_ability(ctx, ch, target)
    if ab is not None:
        return {"type": "use_ability", "hero": hero, "ability": ab.id, "target": target.id}
    if dist(ctx, ch.pos.cell(), target.pos.cell()) <= atk.range:
        return {"type": "attack", "hero": hero, "target": target.id}
    if pt.turn.movement_left > 0:
        mv = _approach(pt, ctx, hero, target, atk.range)
        if mv:
            return mv
    return {"type": "end_turn", "hero": hero}


def kiting(pt, ctx, hero, rng):
    ch = pt.characters[hero]
    atk = weapon_attack(ctx, ch)
    foes = visible_enemies(pt)
    if atk.range <= 1 or not foes:
        return aggressive(pt, ctx, hero, rng)
    here = ch.pos.cell()
    adjacent = [e for e in foes if dist(ctx, here, e.pos.cell()) <= 1]
    if adjacent and pt.turn.movement_left > 0:
        moves = legal_moves(pt, ctx, hero)
        def score(c):
            md = min(dist(ctx, c, e.pos.cell()) for e in foes)
            in_range = any(dist(ctx, c, e.pos.cell()) <= atk.range for e in foes)
            return (in_range, md)
        if moves:
            best = max(moves, key=lambda c: (score(c), -c[0], c[1]))
            if score(best)[1] > 1:
                return {"type": "move", "hero": hero, "x": best[0], "y": best[1]}
    target = min(foes, key=lambda e: (e.hp, dist(ctx, here, e.pos.cell()), e.id))
    if dist(ctx, here, target.pos.cell()) <= atk.range:
        return {"type": "attack", "hero": hero, "target": target.id}
    return aggressive(pt, ctx, hero, rng)


def cautious(pt, ctx, hero, rng):
    ch = pt.characters[hero]
    if ch.hp <= ch.max_hp // 2:
        items = heal_items(ctx, ch)
        if items:
            return {"type": "use_item", "hero": hero, "item": items[0]}
    for d in usable_abilities(ctx, ch):
        if is_heal_ability(d):
            wounded = [h for h in pt.hero_chars() if h.alive and h.hp <= h.max_hp // 2]
            if d.target == "self" and ch.hp <= ch.max_hp // 2:
                return {"type": "use_ability", "hero": hero, "ability": d.id}
            if d.target in ("ally", "any_character") and wounded:
                t = min(wounded, key=lambda h: (h.hp / h.max_hp, h.id))
                if dist(ctx, ch.pos.cell(), t.pos.cell()) <= max(1, d.range):
                    return {"type": "use_ability", "hero": hero, "ability": d.id, "target": t.id}
            if d.target == "party" and wounded:
                return {"type": "use_ability", "hero": hero, "ability": d.id}
    foes = visible_enemies(pt)
    if foes and ch.temp_buff is None:
        for d in usable_abilities(ctx, ch):
            if is_buff_ability(d) and d.check is None:
                return {"type": "use_ability", "hero": hero, "ability": d.id}
    return aggressive(pt, ctx, hero, rng)


def random_legal(pt, ctx, hero, rng):
    ch = pt.characters[hero]
    opts = []
    foes = visible_enemies(pt)
    atk = weapon_attack(ctx, ch)
    for e in foes:
        if dist(ctx, ch.pos.cell(), e.pos.cell()) <= atk.range:
            opts.append({"type": "attack", "hero": hero, "target": e.id})
    for c in legal_moves(pt, ctx, hero):
        opts.append({"type": "move", "hero": hero, "x": c[0], "y": c[1]})
    for it in sorted(set(ch.inventory)):
        opts.append({"type": "use_item", "hero": hero, "item": it})
    for d in usable_abilities(ctx, ch):
        tgt = foes[0].id if (d.attack or d.target == "enemy") and foes else None
        if d.target in ("ally", "any_character"):
            tgt = hero
        opts.append({"type": "use_ability", "hero": hero, "ability": d.id, **({"target": tgt} if tgt else {})})
    # moves dominate the option list; sample the action class first
    classes = sorted({o["type"] for o in opts} | {"end_turn"})
    k = rng.choice(classes)
    if k == "end_turn":
        return {"type": "end_turn", "hero": hero}
    return rng.choice([o for o in opts if o["type"] == k])


POLICIES = {"aggressive": aggressive, "kiting": kiting, "cautious": cautious, "random": random_legal}
