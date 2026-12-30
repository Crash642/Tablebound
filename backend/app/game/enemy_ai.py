"""Enemy behaviour (master task §3.3, G09).

1. Enumerate LEGAL actions only (range, movement, cooldown, silence, living visible targets).
   ``hold`` is legal only when no attack is legal: a defensive profile still prefers
   holding its position over advancing/retreating, but never idles next to a target
   (research S3: defensive enemies held 56% of turns in the model).
   ``retreat`` (disengage) is legal only when a hero is adjacent; after it a ranged enemy
   may still shoot if a target is in range (R2 differential vs the S3 model).
2. Weight the legal categories with the enemy definition's ``behaviour.weights``
   (attack / advance / retreat / hold / ability / support); categories with weight 0
   or no legal option are dropped.
3. Pick one category with the server RNG (seeded, cursor in state), then a concrete
   option (uniform RNG among equal options). No legal weighted action -> the turn ends.

Enemies avoid traps they can see (path preference) but a hidden armed trap on their
path fires on them and stops them on its cell, like a hero.

The profile is fixed by the definition: wounds never change weights or stats
(changes only through prepared effects/events). Manual GM control uses the same
``move_to`` / ``do_attack`` / ``use_ability`` functions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.game import grid, sparring
from app.game.catalog import AbilityDef, Attack, EnemyDef, NpcDef, OpApplyEffect, OpHeal
from app.game.state import Character, EngineReject, Pos

if TYPE_CHECKING:
    from app.game.engine import Tx

CATEGORIES = ("attack", "advance", "retreat", "hold", "ability", "support")


def _attacks(tx: "Tx", e: Character) -> list[Attack]:
    d = tx.ctx.catalog.get(e.ref)
    if isinstance(d, (EnemyDef, NpcDef)) and d.body:
        return list(d.body.attacks)
    return []


def _weights(tx: "Tx", e: Character) -> dict[str, float]:
    d = tx.ctx.catalog.get(e.ref)
    if isinstance(d, EnemyDef):
        return {k: float(v) for k, v in d.behaviour.weights.items()}
    return {"hold": 1.0}


def _heroes(tx: "Tx") -> list[Character]:
    return [h for h in tx.pt.hero_chars() if h.alive and tx.in_scene(h) and not sparring.watches(tx.pt, h.id)]


def _min_dist(tx: "Tx", cell: tuple[int, int] | None, heroes: list[Character]) -> int:
    if not heroes:
        return 0
    return min(tx.distance(cell, h.pos.cell()) for h in heroes)


def _attack_options(tx: "Tx", e: Character, at: tuple[int, int] | None) -> list[tuple[int, str]]:
    out = []
    for i, a in enumerate(_attacks(tx, e)):
        for h in _heroes(tx):
            if tx.distance(at, h.pos.cell()) <= a.range:
                out.append((i, h.id))
    return out


def _ability_options(tx: "Tx", e: Character) -> tuple[list[tuple[str, str | None]], list[tuple[str, str | None]]]:
    """(offensive, support) options among usable active abilities."""
    from app.game import effects as fx
    off: list[tuple[str, str | None]] = []
    sup: list[tuple[str, str | None]] = []
    if fx.has_control(e, "silence"):
        return off, sup
    allies = [c for c in tx.pt.enemies() if c.alive and tx.in_scene(c)]
    for ab in e.abilities:
        d = tx.ctx.catalog.defs.get(ab)
        if not isinstance(d, AbilityDef) or d.passive or e.cooldowns.get(ab, 0) > 0:
            continue
        if d.target in ("area", "object"):
            continue
        if d.attack is not None or d.target == "enemy":
            rng = d.attack.range if d.attack else max(1, d.range)
            for h in _heroes(tx):
                if tx.distance(e.pos.cell(), h.pos.cell()) <= rng:
                    off.append((ab, h.id))
            continue
        heals = any(isinstance(o, OpHeal) for o in d.ops)
        buffs = any(isinstance(o, OpApplyEffect) for o in d.ops)
        if d.target == "self":
            if fx.idle(tx, list(d.ops), e, e) is None and ((heals and e.hp < e.max_hp) or (buffs and e.temp_buff is None)):
                sup.append((ab, None))
        elif d.target == "ally":
            for a in allies:
                if tx.distance(e.pos.cell(), a.pos.cell()) <= max(1, d.range):
                    if fx.idle(tx, list(d.ops), e, a) is None and ((heals and a.hp < a.max_hp) or (buffs and a.temp_buff is None)):
                        sup.append((ab, a.id))
    return off, sup


def _move_options(tx: "Tx", e: Character) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """(advance cells, retreat cells) reachable this turn."""
    sp = tx.space(e.id)
    start = e.pos.cell()
    if sp is None or start is None or tx.pt.turn.movement_left <= 0:
        return [], []
    heroes = _heroes(tx)
    if not heroes:
        return [], []
    here = _min_dist(tx, start, heroes)
    cells = grid.reachable(sp, start, tx.pt.turn.movement_left)
    adv = [c for c in cells if _min_dist(tx, c, heroes) < here] if here > 1 else []
    # retreat is a disengage: legal only when a hero is adjacent (research S3 model, R2-S3-diff D7:
    # an always-legal retreat let cautious ranged enemies kite into the fog for 40 rounds)
    ret = [c for c in cells if _min_dist(tx, c, heroes) > here] if here <= 1 else []
    return adv, ret


def legal_actions(tx: "Tx", e: Character) -> dict[str, list]:
    acts: dict[str, list] = {}
    atk = _attack_options(tx, e, e.pos.cell())
    if atk:
        acts["attack"] = atk
    adv, ret = _move_options(tx, e)
    if adv and not atk:
        acts["advance"] = adv
    if ret:
        acts["retreat"] = ret
    off, sup = _ability_options(tx, e)
    if off:
        acts["ability"] = off
    if sup:
        acts["support"] = sup
    if not atk:
        acts["hold"] = [None]      # holding is only an option when no attack is legal (research S3)
    return acts


def choose_category(tx: "Tx", e: Character, acts: dict[str, list]) -> str | None:
    w = _weights(tx, e)
    cats = [c for c in CATEGORIES if c in acts and w.get(c, 0) > 0]
    if not cats:
        return None
    scale = 1000
    ints = [max(1, round(w[c] * scale)) for c in cats]
    r = tx.randint(1, sum(ints))
    for c, n in zip(cats, ints):
        r -= n
        if r <= 0:
            return c
    return cats[-1]  # pragma: no cover


def _pick(tx: "Tx", options: list):
    return options[tx.randint(0, len(options) - 1)] if len(options) > 1 else options[0]


def take_turn(tx: "Tx", e: Character) -> None:
    """One auto turn. An action the engine refuses is logged for the GM and the enemy holds instead:
    an enemy's mistake must never roll back (and so block) the hero command that started the enemy phase."""
    try:
        _take_turn(tx, e)
    except EngineReject as err:
        tx.log("enemy_action_failed", "gm", enemy=e.id, code=err.code, message=err.message)


def _take_turn(tx: "Tx", e: Character) -> None:
    acts = legal_actions(tx, e)
    cat = choose_category(tx, e, acts)
    tx.log("enemy_decision", "gm", enemy=e.id, legal=sorted(acts), chosen=cat)
    if cat is None or cat == "hold":
        return
    if cat == "attack":
        i, hid = _pick(tx, acts["attack"])
        do_attack(tx, e, tx.pt.characters[hid], _attacks(tx, e)[i])
    elif cat in ("advance", "retreat"):
        heroes = _heroes(tx)
        cells = acts[cat]
        key = (lambda c: (_min_dist(tx, c, heroes), c)) if cat == "advance" else (lambda c: (-_min_dist(tx, c, heroes), c))
        best = min(cells, key=key)
        move_to(tx, e, best)
        # follow-up attack: after an advance, or a ranged shot after disengaging (research S3 model)
        if e.alive and not tx.end_turn_requested and _weights(tx, e).get("attack", 0) > 0:
            follow = _attack_options(tx, e, e.pos.cell())
            if follow:
                i, hid = _pick(tx, follow)
                do_attack(tx, e, tx.pt.characters[hid], _attacks(tx, e)[i])
    elif cat in ("ability", "support"):
        from app.game.engine import use_ability
        ab, target = _pick(tx, acts[cat])
        use_ability(tx, e, ab, target)


def move_to(tx: "Tx", e: Character, goal: tuple[int, int]) -> None:
    """Walk the path cell by cell; an armed trap on the way fires on the enemy and stops it there."""
    from app.game.engine import _fire_trap, _trap_at
    sp = tx.space(e.id)
    start = e.pos.cell()
    if sp is None or start is None:
        raise EngineReject("no_grid", "this scene has no grid")
    path = grid.find_path(sp, start, goal, tx.pt.turn.movement_left)
    if path is None:
        raise EngineReject("unreachable", "that cell cannot be reached")
    walked = [start]
    trap = None
    for cell in path:
        e.pos = Pos(scene=e.pos.scene, x=cell[0], y=cell[1])
        tx.pt.turn.movement_left -= 1
        walked.append(cell)
        trap = _trap_at(tx, cell)
        if trap is not None:
            break
    tx.log("enemy_moved", "gm" if tx.is_secret_char(e) else "all", enemy=e.id, path=[list(c) for c in walked])
    if trap is not None:
        tx.pt.turn.movement_left = 0
        _fire_trap(tx, e, trap)


def do_attack(tx: "Tx", e: Character, target: Character, atk: Attack) -> None:
    from app.game import combat
    e.hidden = False   # attacking reveals the attacker
    tx.log("attack", "all", attacker=e.id, target=target.id, weapon=atk.name)
    combat.attack_check(tx, e, target, atk, atk.name)
