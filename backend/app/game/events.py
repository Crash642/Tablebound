"""Random / prepared events (master task §4.4, M07; research S5).

Contract
--------
* Exactly four categories (``EventDef.category``): positive, negative, neutral, story.
  Activation ways (random pool check, trigger op, GM command) are NOT separate engines.
* Pools: one optional global pool on the campaign (``Campaign.global_events``) + one optional
  local pool per scene (``Scene.event_pool``). Pools are resolved and shuffled at publication
  (``publish._shuffle_pools``); the playthrough checks candidates **sequentially in that prepared
  order** — never the whole pool, never a fresh random candidate.
* State (``Playthrough.events``, JSON only)::

      {"pools": {"global" | "scene:<id>": {"order": [...], "cursor": n, "cycle": n,
                                          "used": [one-shot ids that fired], "fired": {id: n},
                                          "checks": n, "last_basis": str | None,
                                          "exhausted": bool}},
       "boundary": str | None}          # basis of the last boundary that produced an event

  Transitions reset nothing: a scene's pool state is kept when the party leaves and returns.
* Frequency per pool (``EventPool.frequency``): ``round`` (default; checked once after a full
  round = when the engine emits ``round_started``) or ``turn`` (checked after every **living**
  hero's turn ends; a dead hero's closed turn and enemy turns never check). ``turn`` multiplies
  the expected event rate by the number of heroes (S5) — authoring choice, not rescaled here.
  The same basis (``round:<n>`` / ``turn:<round>:<hero>``) is never checked twice for a pool.
  No check while any pause (narrative / transition / dialogue) is open; the skipped basis is logged.
* One check = the candidate at ``cursor``; the cursor ALWAYS advances (success or failure):
    0. availability: scope fits the pool (global pool: global/any, local pool: local/any),
       ``contexts`` empty or intersecting the scene context (map tags + campaign tags + scene role),
       a one-shot that already fired never runs again, the prepared ops pass ``world_ops.preflight``;
    1. stage 1: digital draw vs p1 = curve(impact) from ``Ruleset.events`` (exp/power/logistic,
       reference R, steepness s, ceiling p_max). p1 < p_min = the event is refused as too extreme;
    2. stage 2: digital system roll of the ruleset dice (no modifier) >= target(stage2_difficulty).
  Total chance per check = p1 * p2 (see ``occurrence_probability``).
* Exhaustion (``exhausted_policy = reshuffle_repeatable``): when the cursor passes the end, a new
  order is drawn with the playthrough RNG from the **repeatable** events only; a one-shot event
  gets exactly one sequential chance per playthrough and never comes back. No repeatable event ->
  the pool is exhausted for good (logged once).
* A pool with ``chance`` (rare meetings of one scene) replaces 1-2 and the walk through the order: every check has this
  very chance, a failed check leaves its event waiting (the cursor stays), a one-shot event leaves the pool only when it
  has really happened, and a boundary inside a fight makes no check. Nothing is spent while the party is elsewhere.
* At most one event fires per boundary (local pool first, then global) — no avalanche.
* Events never consume a hero turn. At a boundary there is no active turn, so an ``end_turn`` op
  of a boundary event is dropped; a GM-triggered event during a turn keeps an explicit ``end_turn``.
* Save (``EventDef.save``): each hero hit by a harmful op (damage, debuff ``apply_effect``) rolls one digital
  system save (ruleset dice + effective stat vs difficulty target, also in physical dice mode, no turn
  spent, logged to all as ``event_save``); success skips the harmful ops for that hero only.
* Subject of the ops (``self`` / ``ally`` / ``enemy`` / item receiver): the hero whose turn just
  ended (turn pools), a living hero of the scene picked with the RNG (round pools), or the active
  hero / first living hero for GM triggers. Spawns use the map spawn point, else the subject's cell.
* GM command ``gm_trigger_event {event}``: GM role only (hosts without GM cannot); bypasses only the
  chance (stages 1+2); scope/context/one-shot/preflight still apply; the cursor does not move.
* Logs: every check / refusal is GM-only (unrevealed pool content stays hidden); a fired event is
  public (``event``) and emitted as hook event ``event_fired`` (quests listen to it).
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field

from app.game import effects as fx
from app.game.catalog import EffectDef, EventDef, OpApplyEffect, OpDamage, OpEndTurn
from app.game.combat import passes
from app.game.rules import EventRules
from app.game.engine import Cmd
from app.game.state import Character, EngineReject
from app.game.world import EventPool
from app.game.world_ops import living_heroes, preflight, require_gm, reserve_spawns, safe_apply, spawn_anchor

if TYPE_CHECKING:
    from app.game.engine import Hooks, Tx

STAGE1_SCALE = 1_000_000


# ------------------------------------------------------------------ pure probability model

def stage1_probability(rules: EventRules, impact: float) -> float:
    """p1 = curve(impact) (research S5). Not clamped to p_min: below p_min the event is refused."""
    r, s = rules.reference_impact, rules.steepness
    x = max(0.0, impact - r) / r
    if rules.curve == "exp":
        return rules.p_max * math.exp(-s * x)
    if rules.curve == "power":
        return rules.p_max * (r / max(impact, r)) ** s
    return rules.p_max * 2.0 / (1.0 + math.exp(s * x))      # logistic


def refused_as_extreme(rules: EventRules, impact: float) -> bool:
    return stage1_probability(rules, impact) < rules.p_min


def stage2_probability(ruleset) -> float:
    """P(sum of the ruleset dice >= target(stage2_difficulty)) — exact enumeration."""
    count, sides = ruleset.dice.count, ruleset.dice.sides
    target = ruleset.target(ruleset.events.stage2_difficulty)
    dist = {0: 1}
    for _ in range(count):
        nxt: dict[int, int] = {}
        for tot, n in dist.items():
            for f in range(1, sides + 1):
                nxt[tot + f] = nxt.get(tot + f, 0) + n
        dist = nxt
    return sum(n for tot, n in dist.items() if tot >= target) / sides ** count


def occurrence_probability(ruleset, impact: float) -> float:
    if refused_as_extreme(ruleset.events, impact):
        return 0.0
    p1 = round(stage1_probability(ruleset.events, impact) * STAGE1_SCALE) / STAGE1_SCALE
    return p1 * stage2_probability(ruleset)


# ------------------------------------------------------------------ state helpers

def _pools(tx: "Tx") -> dict[str, Any]:
    return tx.pt.events.setdefault("pools", {})


def _pool_state(tx: "Tx", key: str, pool: EventPool) -> dict[str, Any]:
    pools = _pools(tx)
    if key not in pools:
        pools[key] = {"order": list(pool.events), "cursor": 0, "cycle": 0, "used": [], "fired": {},
                      "checks": 0, "last_basis": None, "exhausted": False}
    return pools[key]


def _active_pools(tx: "Tx") -> list[tuple[str, EventPool, Literal["local", "global"]]]:
    """Local pool of the current scene first, then the global pool."""
    out: list[tuple[str, EventPool, Literal["local", "global"]]] = []
    if tx.pt.scene is not None:
        sc = tx.ctx.scene_def(tx.pt.scene)
        if sc.event_pool is not None and sc.event_pool.events:
            out.append((f"scene:{sc.id}", sc.event_pool, "local"))
    g = tx.ctx.version.campaign.global_events
    if g is not None and g.events:
        out.append(("global", g, "global"))
    return out


def scene_context(tx: "Tx") -> set[str]:
    ctx: set[str] = set(tx.ctx.version.campaign.tags)
    if tx.pt.scene is not None:
        sc = tx.ctx.scene_def(tx.pt.scene)
        ctx.add(sc.role)
        ctx.update(tx.ctx.map_for(sc).tags)
    return ctx


def _event_def(tx: "Tx", ev_id: str) -> EventDef | None:
    d = tx.ctx.catalog.defs.get(ev_id)
    return d if isinstance(d, EventDef) else None


def _unavailable(tx: "Tx", d: EventDef | None, ps: dict[str, Any], scope: str) -> str | None:
    if d is None:
        return "not_an_event"
    if d.status != "supported":
        return "not_supported"
    if d.scope not in (scope, "any"):
        return "scope"
    if d.contexts and not set(d.contexts) & scene_context(tx):
        return "context"
    if not d.repeatable and d.id in ps["used"]:
        return "one_shot_used"
    return None


def _reshuffle(tx: "Tx", key: str, ps: dict[str, Any], pool: EventPool) -> bool:
    """Exhaustion policy reshuffle_repeatable. Returns False when nothing can come back."""
    rep = [e for e in pool.events if (d := _event_def(tx, e)) is not None and d.repeatable]
    if not rep:
        if not ps["exhausted"]:
            ps["exhausted"] = True
            tx.log("event_pool_exhausted", "gm", pool=key)
        return False
    order = list(rep)
    for i in range(len(order) - 1, 0, -1):          # Fisher-Yates with the playthrough RNG
        j = tx.randint(0, i)
        order[i], order[j] = order[j], order[i]
    ps["order"], ps["cursor"] = order, 0
    ps["cycle"] += 1
    tx.log("event_pool_reshuffled", "gm", pool=key, cycle=ps["cycle"], size=len(order))
    return True


def _subject(tx: "Tx", hero_id: str | None) -> Character | None:
    if hero_id is not None:
        ch = tx.pt.characters.get(hero_id)
        if ch is not None and ch.alive:
            return ch
    living = living_heroes(tx, tx.pt.scene)
    if not living:
        return None
    return living[0] if len(living) == 1 else living[tx.randint(0, len(living) - 1)]


def _harmful(tx: "Tx", op: Any) -> bool:
    if isinstance(op, OpDamage):
        return True
    if isinstance(op, OpApplyEffect):
        e = tx.ctx.catalog.defs.get(op.effect)
        return isinstance(e, EffectDef) and e.effect.polarity == "debuff"
    return False


def _harm_targets(tx: "Tx", op: Any, subject: Character | None) -> list[Character]:
    if op.target == "party":
        return living_heroes(tx)
    return [subject] if subject is not None and subject.side == "hero" and subject.alive else []


def _apply_with_saves(tx: "Tx", d: EventDef, ops: list[Any], subject: Character | None,
                      cell: tuple[int, int] | None) -> None:
    """``EventDef.save``: every hero hit by a harmful op (damage / debuff) makes one digital system save
    (ruleset dice + effective stat vs the difficulty target; always digital, never a hero action).
    A success skips the harmful ops for that hero only; helpful / story ops always apply."""
    assert d.save is not None
    origin = f"event:{d.id}"
    affected: dict[str, Character] = {}
    for op in ops:
        if _harmful(tx, op):
            for h in _harm_targets(tx, op, subject):
                affected.setdefault(h.id, h)
    saved: set[str] = set()
    said = 0
    target = tx.ctx.ruleset.target(d.save.difficulty)
    for hid in [h for h in tx.pt.heroes if h in affected]:
        h = affected[hid]
        faces = tx.roll(tx.ctx.ruleset.dice.count, tx.ctx.ruleset.dice.sides)
        total = sum(faces) + fx.effective_stats(tx.ctx, h).get(d.save.stat, 0)
        ok = passes(tx.ctx.ruleset, faces, total, target)
        if ok:
            saved.add(hid)
        tx.log("event_save", "all", event=d.id, hero=hid, stat=d.save.stat, faces=faces, total=total,
               target=target, success=ok)
    for op in ops:
        if not _harmful(tx, op):
            fx.apply_ops(tx, [op], subject, subject, origin, cell, say=f"e:{d.id}", said=said)
            said += op.op == "narrate"
            continue
        for h in _harm_targets(tx, op, subject):
            if h.id not in saved:
                fx.apply_ops(tx, [op.model_copy(update={"target": "self"})], h, h, origin, cell)


def _fire(tx: "Tx", key: str, ps: dict[str, Any] | None, d: EventDef, subject: Character | None, how: str,
          boundary: bool) -> bool:
    cell = spawn_anchor(tx, None, subject)
    if d.save is None:
        if not safe_apply(tx, list(d.ops), subject, subject, f"event:{d.id}", cell, allow_end_turn=not boundary,
                          say=f"e:{d.id}"):
            return False
    else:
        ops = [op for op in d.ops if not boundary or not isinstance(op, OpEndTurn)]
        reason = preflight(tx, ops, subject, subject, cell)
        if reason is not None:
            tx.log("world_refused", "gm", origin=f"event:{d.id}", reason=reason)
            return False
        reserve_spawns(tx, ops)
        tx.moment(f"e:{d.id}")
        _apply_with_saves(tx, d, ops, subject, cell)
    if ps is not None:
        ps["fired"][d.id] = int(ps["fired"].get(d.id, 0)) + 1
        if not d.repeatable and d.id not in ps["used"]:
            ps["used"].append(d.id)
    tx.log("event", "all", event=d.id, name=d.name, category=d.category, how=how,
           subject=subject.id if subject else None)
    tx.emit("event_fired", event=d.id, category=d.category, how=how, hero=subject.id if subject else None)
    return True


# ------------------------------------------------------------------ the sequential check

def check_pool(tx: "Tx", key: str, pool: EventPool, scope: str, basis: str, hero_id: str | None) -> bool:
    """One sequential check of ``pool`` for ``basis``. Returns True when an event fired."""
    ps = _pool_state(tx, key, pool)
    if ps["last_basis"] == basis:
        return False
    ps["last_basis"] = basis
    if pool.chance is not None:
        return _check_rare(tx, key, ps, pool, scope, basis, hero_id)
    if ps["cursor"] >= len(ps["order"]) and not _reshuffle(tx, key, ps, pool):
        return False
    ev_id = ps["order"][ps["cursor"]]
    ps["cursor"] += 1
    ps["checks"] += 1
    d = _event_def(tx, ev_id)
    reason = _unavailable(tx, d, ps, scope)
    if reason is None and d is not None and refused_as_extreme(tx.ctx.ruleset.events, d.impact):
        reason = "too_extreme"
    if reason is not None:
        tx.log("event_check", "gm", pool=key, event=ev_id, basis=basis, result=reason)
        return False
    assert d is not None
    rules = tx.ctx.ruleset.events
    p1 = stage1_probability(rules, d.impact)
    u = tx.randint(1, STAGE1_SCALE)
    if u > round(p1 * STAGE1_SCALE):
        tx.log("event_check", "gm", pool=key, event=ev_id, basis=basis, result="stage1_failed", p1=round(p1, 6))
        return False
    faces = tx.roll(tx.ctx.ruleset.dice.count, tx.ctx.ruleset.dice.sides)
    target = tx.ctx.ruleset.target(rules.stage2_difficulty)
    if sum(faces) < target:
        tx.log("event_check", "gm", pool=key, event=ev_id, basis=basis, result="stage2_failed", faces=faces,
               target=target)
        return False
    subject = _subject(tx, hero_id)
    fired = _fire(tx, key, ps, d, subject, "random", boundary=True)
    tx.log("event_check", "gm", pool=key, event=ev_id, basis=basis, result="fired" if fired else "refused",
           faces=faces, target=target)
    return fired


def _check_rare(tx: "Tx", key: str, ps: dict[str, Any], pool: EventPool, scope: str, basis: str,
                hero_id: str | None) -> bool:
    """One check of a pool with a ``chance`` of its own: the first event of the order that can still happen here."""
    assert pool.chance is not None
    left = [d for e in ps["order"] if _unavailable(tx, d := _event_def(tx, e), ps, scope) is None and d is not None]
    if not left:
        if not ps["exhausted"]:
            ps["exhausted"] = True
            tx.log("event_pool_exhausted", "gm", pool=key)
        return False
    ps["checks"] += 1
    d, hit = left[0], tx.randint(1, STAGE1_SCALE) <= round(pool.chance * STAGE1_SCALE)
    fired = hit and _fire(tx, key, ps, d, _subject(tx, hero_id), "random", boundary=True)
    tx.log("event_check", "gm", pool=key, event=d.id, basis=basis, result="fired" if fired else "refused" if hit else "chance_failed",
           p1=pool.chance)
    return fired


def _boundary(tx: "Tx", freq: str, basis: str, hero_id: str | None) -> None:
    if tx.pt.outcome is not None or not tx.pt.started:
        return
    pools = [(k, p, s) for k, p, s in _active_pools(tx) if p.frequency == freq and not (p.chance is not None and tx.pt.combat)]
    if not pools:
        return
    if tx.pt.pause is not None:
        tx.log("event_check_skipped", "gm", basis=basis, reason=f"pause:{tx.pt.pause.kind}")
        return
    for key, pool, scope in pools:
        if check_pool(tx, key, pool, scope, basis, hero_id):
            tx.pt.events["boundary"] = basis
            return                                   # at most one event per boundary


def _on_turn_ended(tx: "Tx", character: str = "", **_: Any) -> None:
    ch = tx.pt.characters.get(character)
    if ch is None or ch.side != "hero" or not ch.alive:
        return
    _boundary(tx, "turn", f"turn:{tx.pt.turn.round}:{character}", character)


def _on_round_started(tx: "Tx", round: int = 0, **_: Any) -> None:
    _boundary(tx, "round", f"round:{round}", None)


# ------------------------------------------------------------------ GM command

class GmTriggerEventCmd(Cmd):
    type: Literal["gm_trigger_event"] = "gm_trigger_event"
    event: str = Field(min_length=1, max_length=96)


def _h_gm_trigger_event(tx: "Tx", cmd: GmTriggerEventCmd) -> None:
    require_gm(tx)
    for key, pool, scope in _active_pools(tx):
        if cmd.event in pool.events:
            ps = _pool_state(tx, key, pool)
            d = _event_def(tx, cmd.event)
            reason = _unavailable(tx, d, ps, scope)
            if reason is not None:
                raise EngineReject("event_unavailable", f"the event cannot happen here ({reason})")
            assert d is not None
            act = tx.active_hero()
            subject = act if act is not None else _subject(tx, None)
            if preflight(tx, list(d.ops), subject, subject, spawn_anchor(tx, None, subject)) is not None:
                raise EngineReject("event_unavailable", "the event's effect cannot be applied here")
            _fire(tx, key, ps, d, subject, "gm", boundary=act is None)
            return
    raise EngineReject("event_unavailable", "that event is not prepared for the current context")


# ------------------------------------------------------------------ installer

def install(hooks: "Hooks") -> None:
    hooks.on("turn_ended", _on_turn_ended)
    hooks.on("round_started", _on_round_started)
    hooks.register_command(GmTriggerEventCmd, _h_gm_trigger_event)
