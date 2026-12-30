"""Effects, statuses and ops (ADR-0012 §3; master task §3.4).

Deterministic status policy (research default, documented here and in tests):

* Effective stats = base + class mods + gear stat mods + modifier effects
  (permanent properties, the temporary buff, debuffs), each clamped to
  ``ruleset.stats.effective_min..effective_max``.
* One temporary buff per character: ANY newly applied lasting buff replaces the
  current one (even if weaker or of another type); the old one never returns.
* Debuffs / neutral lasting effects coexist by ``canonical``. Same canonical, policy
  ``ruleset.statuses.debuff_replace``:
  - ``potency_then_remaining``: the new one replaces the old only if potency is higher,
    or potency is equal and its duration is longer than the remaining turns;
  - ``total_harm``: the new one replaces the old only if potency x duration is greater
    than old potency x remaining turns.
  Either way a weaker one never removes or shortens a stronger one.
* Permanent properties (passive abilities, gear) and instant effects never use the buff slot.
* Order at the start of a character's own turn: (1) control immunity -1,
  (2) periodic ticks (debuffs by canonical order, then the buff), (3) control check
  (stun exit is in the engine). At the end of the own turn every lasting status
  loses one turn; at 0 it is removed. When a control effect ends, the character
  gains ``control_immunity_turns`` of control immunity; a control effect never
  lasts more than ``max_control_turns`` and a new control effect never lands (nor
  refreshes) while the character is already under a control effect.
* Retry / reconnect never ticks: ticks only happen inside the turn transition of an
  accepted command.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.game import sparring
from app.game.catalog import (
    AbilityDef, ClassDef, EffectDef, EffectDef_, EncounterDef, GearDef, OpApplyEffect, OpAtmosphere, OpDamage, OpEndTurn, OpNpcState,
    OpGiveItem, OpHeal, OpNarrate, OpRemoveEffect, OpRemoveItem, OpRevealArea, OpSetFlag, OpSpawnEncounter,
    OpStartQuest, WeaponDef,
)
from app.game.rules import STATS
from app.game.stage import line_key
from app.game.state import Character, EngineReject, StatusInst

if TYPE_CHECKING:
    from app.game.engine import EngineContext, Tx


# ------------------------------------------------------------------ derived values

def _effect(ctx: "EngineContext", ref: str) -> EffectDef_:
    d = ctx.catalog.get(ref)
    if not isinstance(d, EffectDef):
        raise EngineReject("bad_reference", f"{ref} is not an effect")
    return d.effect


def _weapon(ctx: "EngineContext", ch: Character) -> WeaponDef | None:
    ref = ch.equipped.get("weapon")
    d = ctx.catalog.defs.get(ref) if ref else None
    return d if isinstance(d, WeaponDef) else None


def _gear(ctx: "EngineContext", ch: Character) -> list[GearDef]:
    out = []
    for slot in ("armor", "shield", "accessory"):
        ref = ch.equipped.get(slot)  # type: ignore[call-overload]
        if ref:
            d = ctx.catalog.get(ref)
            if isinstance(d, GearDef):
                out.append(d)
    return out


def active_modifiers(ctx: "EngineContext", ch: Character) -> list[EffectDef_]:
    mods = [_effect(ctx, r) for r in ch.permanent_effects]
    if ch.temp_buff is not None:
        mods.append(_effect(ctx, ch.temp_buff.ref))
    mods.extend(_effect(ctx, s.ref) for _, s in sorted(ch.debuffs.items()))
    return mods


def effective_stats(ctx: "EngineContext", ch: Character) -> dict[str, int]:
    rs = ctx.ruleset.stats
    vals = {s: ch.base_stats.get(s, 0) for s in STATS}  # type: ignore[call-overload]
    if ch.class_id:
        cls = ctx.catalog.get(ch.class_id)
        if isinstance(cls, ClassDef):
            for s, v in cls.stat_mods.items():
                vals[s] += v
    for g in _gear(ctx, ch):
        for s, v in g.stat_mods.items():
            vals[s] += v
    for e in active_modifiers(ctx, ch):
        for s, v in e.stat_mods.items():
            vals[s] += v
    return {s: max(rs.floor, min(rs.effective_max, v)) for s, v in vals.items()}


def defense(ctx: "EngineContext", ch: Character) -> int:
    v = ctx.ruleset.eval(ctx.ruleset.derived.defense, effective_stats(ctx, ch))
    v += sum(g.defense for g in _gear(ctx, ch))
    v += sum(e.defense_mod for e in active_modifiers(ctx, ch))
    return max(0, v)


def has_control(ch: Character, control: str) -> bool:
    return any(s.control == control for s in ch.debuffs.values()) or (
        ch.temp_buff is not None and ch.temp_buff.control == control)


def silenced(ctx: "EngineContext", ch: Character, d: AbilityDef) -> bool:
    """Does the silence on ``ch`` close this ability? B5.3: not the one that is made to lift it — without an attack or a check, on
    oneself, and its cleansing names every silence that is on the hero now. It is told by what the ability does, not by its name."""
    if not has_control(ch, "silence"):
        return False
    held = {s.canonical for s in (*ch.debuffs.values(), *([ch.temp_buff] if ch.temp_buff else [])) if s.control == "silence"}
    lifts = {c for op in d.ops if isinstance(op, OpApplyEffect) and op.target == "self" and (e := _effect(ctx, op.effect)).mode == "instant"
             for c in e.cleanses} if d.attack is None and d.check is None and d.target == "self" else set()
    return not held <= lifts


def movement(ctx: "EngineContext", ch: Character) -> int:
    if has_control(ch, "root") or has_control(ch, "stun"):
        return 0
    v = ctx.ruleset.eval(ctx.ruleset.derived.movement, effective_stats(ctx, ch))
    v += sum(g.movement_mod for g in _gear(ctx, ch))
    w = _weapon(ctx, ch)
    if w is not None:
        v += w.movement_mod          # heavy weapon counterweight (<= 0)
    # the ruleset floor also holds after permanent gear penalties (R2: tower shield + chain gave 0 movement);
    # temporary effects (slow) may still go below it
    v = max(ctx.ruleset.derived.movement.min, v)
    v += sum(e.movement_mod for e in active_modifiers(ctx, ch))
    return max(0, v)


def damage_bonus(ctx: "EngineContext", ch: Character, melee: bool, magic: bool = False) -> int:
    """Effect damage mods + melee stat bonus (range-1 non-magic attacks) or spell bonus (magic attacks)."""
    v = sum(e.damage_mod for e in active_modifiers(ctx, ch))
    spell = ctx.ruleset.derived.spell_damage_bonus
    if magic and spell is not None:
        v += ctx.ruleset.eval(spell, effective_stats(ctx, ch))
    elif melee and not magic:
        v += ctx.ruleset.eval(ctx.ruleset.derived.melee_damage_bonus, effective_stats(ctx, ch))
    return v


def max_hp_for(ctx: "EngineContext", base_stats: dict[str, int], class_id: str | None, fixed: int | None = None) -> int:
    """Max HP is fixed at spawn from base + class (never recomputed on wounds or gear swaps)."""
    if fixed is not None:
        return fixed
    rs = ctx.ruleset.stats
    vals = {s: base_stats.get(s, 0) for s in STATS}
    bonus = 0
    if class_id:
        cls = ctx.catalog.get(class_id)
        if isinstance(cls, ClassDef):
            for s, v in cls.stat_mods.items():
                vals[s] += v
            bonus = cls.hp_bonus
    vals = {s: max(rs.floor, min(rs.effective_max, v)) for s, v in vals.items()}
    return max(1, ctx.ruleset.eval(ctx.ruleset.derived.hp, vals) + bonus)


def resists(ctx: "EngineContext", ch: Character, canonical: str) -> bool:
    return any(canonical in g.resist for g in _gear(ctx, ch))


# ------------------------------------------------------------------ hp changes

def _aud(tx: "Tx", ch: Character) -> str:
    return "gm" if tx.is_secret_char(ch) else "all"


def deal_damage(tx: "Tx", ch: Character, amount: int, source: str | None, cause: str) -> int:
    if not ch.alive or amount <= 0:
        return 0
    dealt = min(ch.hp, amount)
    ch.hp -= dealt
    tx.log("damage", _aud(tx, ch), target=ch.id, amount=dealt, source=source, cause=cause, hp=ch.hp, max_hp=ch.max_hp)
    if ch.hp <= 0:
        kill(tx, ch, source)
    return dealt


def heal(tx: "Tx", ch: Character, amount: int, source: str | None, cause: str) -> int:
    if not ch.alive or amount <= 0:
        return 0
    healed = min(ch.max_hp - ch.hp, amount)
    ch.hp += healed
    tx.log("heal", _aud(tx, ch), target=ch.id, amount=healed, source=source, cause=cause, hp=ch.hp, max_hp=ch.max_hp)
    return healed


def kill(tx: "Tx", ch: Character, source: str | None) -> None:
    if sparring.falls(tx, ch, source):
        return
    ch.alive = False
    ch.hp = 0
    ch.temp_buff = None
    ch.debuffs = {}
    # owner decision (F07): with no hero left alive the game ends — a lenient attempt can no longer be used
    final = (ch.side != "hero" or tx.pt.death_mode == "permadeath" or ch.revive_left <= 0
             or not any(h.alive for h in tx.pt.hero_chars()))
    tx.log("death", _aud(tx, ch), target=ch.id, side=ch.side, source=source, permanent=final)
    tx.emit("character_died", character=ch.id, source=source)


# ------------------------------------------------------------------ statuses

def apply_effect(tx: "Tx", target: Character, ref: str, source: str | None) -> bool:
    """Apply an effect definition to ``target`` following the status policy. Returns True if it landed."""
    if not target.alive:
        return False
    e = _effect(tx.ctx, ref)
    aud = _aud(tx, target)
    if e.mode == "instant":
        if e.damage:
            deal_damage(tx, target, e.damage, source, ref)
        if e.heal:
            heal(tx, target, e.heal, source, ref)
        for canon in e.cleanses:
            if canon in target.debuffs:
                _remove(tx, target, canon, "cleansed")
        return True
    if e.polarity != "buff" and resists(tx.ctx, target, e.canonical):
        tx.log("status_resisted", aud, target=target.id, effect=ref, canonical=e.canonical, reason="gear", source=source)
        return False
    duration = e.duration_turns
    if e.mode == "control":
        if target.control_immunity > 0:
            tx.log("status_resisted", aud, target=target.id, effect=ref, canonical=e.canonical, reason="control_immunity", source=source)
            return False
        if any(s.mode == "control" for s in target.debuffs.values()):
            # no refresh / replacement while controlled: otherwise two stunners chain-lock a character
            tx.log("status_resisted", aud, target=target.id, effect=ref, canonical=e.canonical, reason="already_controlled", source=source)
            return False
        duration = min(duration, tx.ctx.ruleset.statuses.max_control_turns)
    # C-ENG-04: an effect of N turns counts N turns the owner really has. A buff taken for free is used in this very
    # turn, so it counts; a harm (a trap, a failed risk) and anything that lands after the turn's check do not:
    # otherwise a one-turn effect ended with the turn it came in (the berserk elixir, the stun of a rune did nothing)
    own = tx.pt.turn.active == target.id and not tx.turn_counted
    late = e.mode == "periodic" or e.polarity != "buff" or tx.turn_spent == target.id
    inst = StatusInst(ref=ref, canonical=e.canonical, polarity=e.polarity, mode=e.mode,  # type: ignore[arg-type]
                      potency=e.potency, remaining=duration, control=e.control, source=source, fresh=own and late)
    if e.polarity == "buff":
        old = target.temp_buff
        target.temp_buff = inst
        tx.log("buff_applied", aud, target=target.id, effect=ref, canonical=e.canonical, source=source,
               replaced=old.ref if old else None, remaining=duration)
        return True
    old = target.debuffs.get(e.canonical)
    if old is not None:
        if tx.ctx.ruleset.statuses.debuff_replace == "total_harm":
            # potency x remaining turns; the new one must be strictly worse for the target;
            # equal harm -> the higher potency wins (research S4 policy, R2-S4 exhaustive check)
            stronger = (e.potency * duration, e.potency) > (old.potency * old.remaining, old.potency)
        else:
            stronger = e.potency > old.potency or (e.potency == old.potency and duration > old.remaining)
        if not stronger:
            tx.log("status_kept", aud, target=target.id, effect=ref, canonical=e.canonical, source=source,
                   kept=old.ref, remaining=old.remaining)
            return False
    target.debuffs[e.canonical] = inst
    tx.log("debuff_applied", aud, target=target.id, effect=ref, canonical=e.canonical, source=source,
           replaced=old.ref if old else None, remaining=duration)
    return True


def _remove(tx: "Tx", ch: Character, canonical: str, reason: str) -> None:
    inst = ch.debuffs.pop(canonical)
    if inst.mode == "control":
        ch.control_immunity = tx.ctx.ruleset.statuses.control_immunity_turns
    tx.log("status_ended", _aud(tx, ch), target=ch.id, canonical=canonical, effect=inst.ref, reason=reason)


def remove_status(tx: "Tx", ch: Character, canonical: str, reason: str) -> bool:
    if canonical in ch.debuffs:
        _remove(tx, ch, canonical, reason)
        return True
    if ch.temp_buff is not None and ch.temp_buff.canonical == canonical:
        ref = ch.temp_buff.ref
        ch.temp_buff = None
        tx.log("status_ended", _aud(tx, ch), target=ch.id, canonical=canonical, effect=ref, reason=reason)
        return True
    return False


def start_of_turn(tx: "Tx", ch: Character) -> None:
    """Steps (1) and (2) of the turn-start order."""
    if ch.control_immunity > 0:
        ch.control_immunity -= 1
    ticking = [s for _, s in sorted(ch.debuffs.items()) if s.mode == "periodic"]
    if ch.temp_buff is not None and ch.temp_buff.mode == "periodic":
        ticking.append(ch.temp_buff)
    for s in ticking:
        if not ch.alive:
            break
        e = _effect(tx.ctx, s.ref)
        if e.damage:
            deal_damage(tx, ch, e.damage, s.source, s.ref)
        if e.heal:
            heal(tx, ch, e.heal, s.source, s.ref)


def end_of_turn(tx: "Tx", ch: Character) -> None:
    for canon in sorted(ch.debuffs):
        s = ch.debuffs[canon]
        if s.fresh:                       # C-ENG-04: taken this very turn — counting starts with its first tick
            s.fresh = False
            continue
        s.remaining -= 1
        if s.remaining <= 0:
            _remove(tx, ch, canon, "expired")
    if ch.temp_buff is not None and ch.temp_buff.fresh:
        ch.temp_buff.fresh = False
    elif ch.temp_buff is not None:
        ch.temp_buff.remaining -= 1
        if ch.temp_buff.remaining <= 0:
            remove_status(tx, ch, ch.temp_buff.canonical, "expired")
    for k in sorted(ch.cooldowns):
        ch.cooldowns[k] -= 1
        if ch.cooldowns[k] <= 0:
            del ch.cooldowns[k]


# ------------------------------------------------------------------ ops

def removal_actor(tx: "Tx", source: Character | None) -> Character | None:
    """F03: the hero an op list acts for — the same receiver rule as ``give_item`` (the source hero, else the hero
    whose turn it is)."""
    return source if source is not None and source.side == "hero" else tx.active_hero()


def _held_count(ch: Character, item: str) -> int:
    return ch.inventory.count(item) + sum(1 for v in ch.equipped.values() if v == item)


def plan_removals(tx: "Tx", ops: list[Any], source: Character | None) -> tuple[list[tuple[Character, str, int]], str | None]:
    """F03: who gives up what for ALL the ``remove_item`` ops of one op list, checked together before anything runs.

    Returns (plan, None) — plan = [(hero, item, n)] — or ([], "missing_item:<item>") when the removals cannot all be
    covered (then the list must apply nothing). "actor": only the acting hero's own items (inventory and equipped);
    "party": the actor first, then the other living heroes in party order, combined."""
    removes = [op for op in ops if isinstance(op, OpRemoveItem)]
    if not removes:
        return [], None
    actor = removal_actor(tx, source)
    left: dict[str, dict[str, int]] = {}      # hero id -> item -> copies still available to this list

    def avail(ch: Character, item: str) -> int:
        return left.setdefault(ch.id, {}).setdefault(item, _held_count(ch, item))

    plan: list[tuple[Character, str, int]] = []
    for op in removes:
        if actor is None:
            return [], f"missing_item:{op.item}"
        givers = [actor]
        if op.from_ == "party":
            givers += [h for h in tx.pt.hero_chars() if h.alive and h.id != actor.id]
        need = op.count
        for ch in givers:
            n = min(need, avail(ch, op.item))
            if n:
                left[ch.id][op.item] -= n
                plan.append((ch, op.item, n))
                need -= n
            if need == 0:
                break
        if need:
            return [], f"missing_item:{op.item}"
    return plan, None


def remove_items(tx: "Tx", hero: Character, item: str, n: int, origin: str) -> None:
    """Take ``n`` copies of ``item`` from ``hero`` (carried copies first, then an equipped one) and tell the table."""
    for _ in range(n):
        if item in hero.inventory:
            hero.inventory.remove(item)
        else:
            slot = next(k for k, v in hero.equipped.items() if v == item)
            hero.equipped[slot] = None
    tx.log("item_removed", "all", hero=hero.id, item=item, count=n, origin=origin)
    tx.emit("item_removed", hero=hero.id, item=item, count=n, origin=origin)

def _targets(tx: "Tx", target_kind: str, source: Character | None, primary: Character | None) -> list[Character]:
    if target_kind == "self":
        who = source or primary          # a trap has no owner: «self» is whoever set it off (0.3.3)
        return [who] if who else []
    if target_kind in ("enemy", "ally", "any_character"):
        return [primary] if primary else ([source] if source and target_kind == "ally" else [])
    if target_kind == "party":
        if source is not None and source.id in sparring.fighters(tx.pt):
            return [source]              # in the ring everybody is on their own
        return [c for c in tx.pt.hero_chars() if c.alive]
    raise EngineReject("unsupported_mechanic", f"op target '{target_kind}' is not supported by the engine yet")


def idle(tx: "Tx", ops: list[Any], source: Character | None, primary: Character | None) -> str | None:
    """B5.3: why these ops would do nothing at all now; None: something of them would.

    Healing needs somebody hurt: ``full_health`` (the one it is meant for is whole), ``nobody_hurt`` (nobody of the party is).
    A cleansing needs something it can lift: ``nothing_to_lift``; ``no_need``: it does both, and neither is needed. Anything
    else among the ops is a use of its own, and lasting effects are taken before they are needed."""
    party = heals = lifts = False
    for op in ops:
        canon: list[str] = []
        if isinstance(op, OpApplyEffect):
            e = _effect(tx.ctx, op.effect)
            if e.mode != "instant" or e.damage:
                return None
            mends, canon = e.heal > 0, e.cleanses
        elif isinstance(op, OpHeal):
            mends = True
        else:
            return None
        if any(t.alive and (mends and t.hp < t.max_hp or any(c in t.debuffs for c in canon)) for t in _targets(tx, op.target, source, primary)):
            return None
        party, heals, lifts = party or op.target == "party", heals or mends, lifts or bool(canon)
    if not heals and not lifts:
        return None
    return "no_need" if heals and lifts else "nothing_to_lift" if lifts else "nobody_hurt" if party else "full_health"


def apply_ops(tx: "Tx", ops: list[Any], source: Character | None, primary: Character | None,
              origin: str, cell: tuple[int, int] | None = None, *, say: str | None = None,
              said: int | None = None) -> None:
    """Execute typed ops in order. Unsupported ops/targets reject the whole command (never a fake success).

    F03: every ``remove_item`` of the list is checked first; when they cannot all be covered nothing runs and the
    command is refused (world systems preflight the same check and skip the list instead).

    ``say``: where these ops stand in the campaign (``app.game.stage``: «t:scene/trigger», …) — every narration among
    them carries its own name to the reader, so the same words said elsewhere are another line. ``said``: these are only
    a part of the list, and so many of its narrations stand before them (the caller has named the moment itself)."""
    removals, missing = plan_removals(tx, ops, source)
    if missing is not None:
        raise EngineReject("missing_item", "the items to hand over are not carried")
    pending_removals = iter(removals)
    from app.game.narrative import keep, moment
    whole, before = sum(op.op == "narrate" for op in ops) + (said or 0), tx.ahead
    tx.ahead = whole > (said or 0) or before
    if say is not None and ops and said is None:
        moment(tx, say)
    said = first = said or 0
    for op in ops:
        # what stands before the first line of its list is told by that line, everything else by the line above it;
        # a list without lines is told together with the step that has brought it about
        tx.ahead = said == first if whole > first else before
        handler = tx.ctx.hooks.op_handlers.get(op.op)
        if handler is not None:
            handler(tx, op, source, primary, origin)
            continue
        if isinstance(op, OpDamage):
            for t in _targets(tx, op.target, source, primary):
                deal_damage(tx, t, op.amount, source.id if source else None, origin)
                if tx.pt.campaign_id == "witches_spoon" and tx.pt.world.get("spoon", {}).pop("puller", None) == t.id:
                    tx.pt.flags["sacrifice"] = not t.alive
        elif isinstance(op, OpHeal):
            for t in _targets(tx, op.target, source, primary):
                heal(tx, t, op.amount, source.id if source else None, origin)
        elif isinstance(op, OpApplyEffect):
            for t in _targets(tx, op.target, source, primary):
                apply_effect(tx, t, op.effect, source.id if source else None)
        elif isinstance(op, OpRemoveEffect):
            for t in _targets(tx, op.target, source, primary):
                remove_status(tx, t, op.canonical, "removed")
        elif isinstance(op, OpGiveItem):
            receiver = source if source is not None and source.side == "hero" else tx.active_hero()
            if receiver is None:
                raise EngineReject("unsupported_mechanic", "give_item needs a receiving hero")
            for _ in range(op.count):
                item = op.item
                if item is None and op.group is not None:
                    members = tx.ctx.catalog.group_members(op.group)
                    if not members:
                        raise EngineReject("bad_reference", f"group {op.group} is empty")
                    item = members[tx.randint(0, len(members) - 1)]
                if item is None:
                    raise EngineReject("bad_reference", "give_item without item or group")
                tx.give_item(receiver, item, origin)
        elif isinstance(op, OpRemoveItem):
            need = op.count
            while need > 0:
                hero, item, n = next(pending_removals)
                remove_items(tx, hero, item, n, origin)
                need -= n
        elif isinstance(op, OpSpawnEncounter):
            enc = tx.ctx.catalog.get(op.encounter)
            if not isinstance(enc, EncounterDef):
                raise EngineReject("bad_reference", f"{op.encounter} is not an encounter")
            near = cell or (source.pos.cell() if source else None)
            tx.spawn_encounter(enc, near, origin)
        elif isinstance(op, OpSetFlag):
            if tx.pt.campaign_id == "witches_spoon":
                from app.game.spoon import record_flag
                record_flag(tx, source, op.flag)
            keep(tx, "flag", op.flag, tx.pt.flags.get(op.flag))
            tx.pt.flags[op.flag] = op.value
            tx.log("flag", "gm", flag=op.flag, value=op.value)
            tx.emit("flag_set", flag=op.flag, value=op.value)
        elif isinstance(op, OpStartQuest):
            q = tx.pt.quests.setdefault(op.quest, {"status": "active", "progress": 0})
            if q.get("status") not in ("active", "done"):
                q["status"] = "active"
            tx.log("quest_started", "gm", quest=op.quest)
            tx.emit("quest_started", quest=op.quest)
        elif isinstance(op, OpNarrate):
            ref = f"{say}#{said}" if say is not None else None
            said += 1
            if tx.pt.campaign_id == "witches_spoon" and not tx._private and op.text_id.startswith("sp."):
                from app.game.narrative import queue_line
                queue_line(tx, op.text_id, op.audio, ref)
                tx.emit("narrate", text_id=op.text_id)
                continue
            tx.log("narrate", "all", text_id=op.text_id,
                   text=tx.ctx.version.campaign.texts.get(op.text_id, ""),     # D23: readable in the chronicle
                   **({"audio": op.audio} if op.audio else {}),               # U10: its voice-over
                   **({"key": line_key(tx.pt.campaign_id, ref), "play": tx.play_id()} if ref else {}))
            tx.emit("narrate", text_id=op.text_id)
        elif isinstance(op, OpRevealArea):
            tx.reveal_area(op.area)
        elif isinstance(op, OpAtmosphere):
            tx.scene_state().atmosphere = op.asset
            tx.log("atmosphere", "all", asset=op.asset)
        elif isinstance(op, OpNpcState):
            tx.set_npc_state(op.scene, op.npc, op.state, op.icon)
        elif isinstance(op, OpEndTurn):
            tx.interrupt_turn(origin)
        else:  # pragma: no cover - the Op union is closed
            raise EngineReject("unsupported_mechanic", f"op {getattr(op, 'op', op)} is not supported")
    tx.ahead = before
