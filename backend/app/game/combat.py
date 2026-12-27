"""Meaningful checks and attacks (ADR-0012 §3).

A check = dice of ``ruleset.dice`` + effective stat + bonuses vs a target number
(difficulty target or the defender's defense). Hero checks use the playthrough's
dice mode; enemies and system checks are always digital (server RNG).

In physical mode a hero check becomes a ``PendingCheck``: the context (target
number, modifier, dice, what happens next) is fixed when it is created, the hero
submits the faces once with ``roll`` and the continuation registered for the
check ``kind`` applies the result. Every resolved hero/enemy check ends the
acting character's turn exactly once (the engine performs the end).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable

from app.game import sparring
from app.game.catalog import Attack
from app.game.effects import apply_ops, damage_bonus, deal_damage, defense, effective_stats
from app.game.state import Character, EngineReject, PendingCheck, Playthrough

if TYPE_CHECKING:
    from app.game.engine import Tx

# kind -> continuation(tx, pending, success, faces, total)
Continuation = Callable[["Tx", PendingCheck, bool, list[int], int], None]
CONTINUATIONS: dict[str, Continuation] = {}


def register_check_kind(kind: str, fn: Continuation) -> None:
    """Extension point (WORLD: risky dialogue options, real-world challenges...)."""
    CONTINUATIONS[kind] = fn


def start_check(tx: "Tx", actor: Character, kind: str, stat: str, target: int, bonus: int,
                context: dict[str, Any], system: bool = False) -> PendingCheck | None:
    """Create a check. Digital (or enemy/system) checks resolve now; physical hero checks stay pending.

    Returns the pending check when one was left open.
    """
    if kind not in CONTINUATIONS:
        raise EngineReject("unsupported_mechanic", f"check kind {kind} has no handler")
    dice = tx.ctx.ruleset.dice
    modifier = effective_stats(tx.ctx, actor).get(stat, 0) + bonus
    pc = PendingCheck(id=f"chk-{tx.pt.check_seq + 1}", hero=actor.id, kind=kind, stat=stat,  # type: ignore[arg-type]
                      target=target, modifier=modifier, dice_count=dice.count, dice_sides=dice.sides,
                      context=context)
    tx.pt.check_seq += 1
    if actor.side == "hero" and tx.pt.dice_mode == "physical" and not system:
        tx.pt.pending = pc
        tx.log("check_pending", "all", check=pc.id, hero=actor.id, kind=kind, stat=stat, target=target,
               modifier=modifier, dice=f"{dice.count}d{dice.sides}", **check_subject(pc, tx.pt))
        return pc
    faces = tx.roll(dice.count, dice.sides)
    resolve_check(tx, pc, faces, source="digital")
    return None


def check_subject(pc: PendingCheck, pt: Playthrough) -> dict[str, Any]:
    """What a check is about, for the roll card (night task §2): the character it is made against (``against``: the
    other side — a phone shows it as a roll against its hero) or on (``on``: an ally, e.g. a revival), the object,
    item, ability or the conversation partner (``npc``). Ids only — the log resolves the player-facing names when it
    records the entry (hidden objects stay unnamed); nothing the check's audience may not know is added."""
    c = pc.context
    out: dict[str, Any] = {}
    if isinstance(c.get("target"), str) and c.get("target"):
        actor, target = pt.characters.get(pc.hero), pt.characters.get(c["target"])
        hostile = actor is not None and target is not None and sparring.against(pt, actor, target)
        out["against" if hostile else "on"] = c["target"]
    if isinstance(c.get("object"), str):
        out["object"] = c["object"]
    if isinstance(c.get("item"), str):
        out["item"] = c["item"]
    if pc.kind == "attack" and isinstance(c.get("origin"), str):
        out["origin"] = c["origin"]
    if isinstance(c.get("ability"), str):
        out["ability"] = c["ability"]
    if isinstance(c.get("npc"), str):
        out["npc"] = c["npc"]
    return out


def passes(ruleset: Any, faces: list[int], total: int, target: int) -> bool:
    """«Double one always fails» holds for EVERY check (docs/BALANCE.md, audit C-ENG-01), also for the system saves that
    are not a hero's action: noticing a trap, escaping it, the save against an event."""
    if ruleset.combat.fumble == "min_roll_fail" and all(f == 1 for f in faces):
        return False
    return total >= target


def resolve_check(tx: "Tx", pc: PendingCheck, faces: list[int], source: str) -> bool:
    # P1: a check made inside a private conversation stays private however it is resolved (digital at once or
    # physical faces entered later, outside the conversation command)
    with tx.private(pc.context.get("private")):
        return _resolve_check(tx, pc, faces, source)


def _resolve_check(tx: "Tx", pc: PendingCheck, faces: list[int], source: str) -> bool:
    total = sum(faces) + pc.modifier
    crit = False
    rules = tx.ctx.ruleset.combat
    # «double one always fails» holds for every check — a lock, a risky answer, a revival — not only an attack
    # (docs/BALANCE.md, the ruleset notes; audit C-ENG-01); the critical +2 damage stays an attack's
    contest = pc.kind == "dispute"       # bare dice against each other: nothing is passed or failed
    success = contest or passes(tx.ctx.ruleset, faces, total, pc.target)
    fumble = not contest and rules.fumble == "min_roll_fail" and all(f == 1 for f in faces)
    if pc.kind == "attack" and success and all(f == pc.dice_sides for f in faces) and rules.crit != "none":
        crit = True
    actor = tx.pt.characters.get(pc.hero)
    aud = "gm" if actor is not None and tx.is_secret_char(actor) else "all"
    tx.log("check", aud, check=pc.id, actor=pc.hero, kind=pc.kind, stat=pc.stat, faces=faces,
           modifier=pc.modifier, total=total, target=pc.target, success=success, crit=crit, fumble=fumble,
           source=source, sides=pc.dice_sides, **check_subject(pc, tx.pt))
    if tx.pt.pending is not None and tx.pt.pending.id == pc.id:
        tx.pt.pending = None
    pc.context["_crit"] = crit
    free = bool(pc.context.get("free"))  # an answer to a question put to everybody: nobody's turn is spent on it
    tx.turn_spent = None if free else pc.hero      # what lands now comes after the turn's one action (effects.apply_effect)
    try:
        CONTINUATIONS[pc.kind](tx, pc, success, faces, total)
    finally:
        tx.turn_spent = None
    if not free:
        tx.request_end_turn(pc.hero)
    return success


# ------------------------------------------------------------------ attacks

def unarmed(tx: "Tx") -> Attack:
    return Attack(name="unarmed", stat="strength", range=1, damage=tx.ctx.ruleset.combat.unarmed_damage)


def strike_kind(ctx: Any, attack: Attack, origin: str) -> dict[str, bool]:
    """Which bonus the damage of an attack takes."""
    from app.game.catalog import WeaponDef
    src = ctx.catalog.defs.get(origin)
    if isinstance(src, WeaponDef) and src.flat:
        return {"melee": False, "magic": False}
    # magic: a magic-category weapon, or a non-weapon attack (ability / item) driven by intellect
    magic = src.category == "magic" if isinstance(src, WeaponDef) else attack.stat == "intellect"
    # melee: a melee-category weapon (a spear reaching 2 cells is still melee), otherwise an adjacent attack
    melee = src.category == "melee" if isinstance(src, WeaponDef) else attack.range == 1
    return {"melee": melee, "magic": magic}


def hit_damage(ctx: Any, attacker: Character, attack: Attack, *, melee: bool, magic: bool, crit: bool = False) -> int:
    """What one hit takes off: in play and on every card that promises it (the lobby, the change of a weapon).
    A control attack (damage 0: sand in the eyes, a net, a howl) only applies its on-hit effects — no stat bonus, no
    critical and no minimum damage turn it into a wound."""
    if attack.damage <= 0:
        return 0
    rules = ctx.ruleset.combat
    dmg = attack.damage + damage_bonus(ctx, attacker, melee=melee, magic=magic)
    if crit:
        dmg = dmg * 2 if rules.crit == "max_roll_double" else dmg + 2
    return max(rules.min_damage_on_hit, dmg)


def attack_check(tx: "Tx", attacker: Character, target: Character, attack: Attack, origin: str,
                 extra_ops: list[Any] | None = None) -> PendingCheck | None:
    """An active attack is ALWAYS a check vs the target's defense (no auto-hit, even 'unblockable')."""
    ctx = {"target": target.id, "attack": attack.model_dump(mode="json"), "origin": origin,
           **strike_kind(tx.ctx, attack, origin), "extra_ops": [o.model_dump(mode="json") for o in (extra_ops or [])]}
    sparring.struck(tx.pt, attacker)
    return start_check(tx, attacker, "attack", attack.stat, defense(tx.ctx, target), attack.accuracy, ctx)


def _attack_cont(tx: "Tx", pc: PendingCheck, success: bool, faces: list[int], total: int) -> None:
    from app.game.catalog import ConsumableDef
    _strike(tx, pc, success)
    # a thrown or read item with a declared risk («Риск: проверка ..., при провале — ...») is paid for whether it hit or
    # not; the second roll is the system's (like a trap's save): the turn's one action was the attack
    src = tx.ctx.catalog.defs.get(pc.context.get("origin", ""))
    if isinstance(src, ConsumableDef) and src.risk_check is not None and src.risk and tx.pt.characters[pc.hero].alive:
        start_check(tx, tx.pt.characters[pc.hero], "use_item", src.risk_check.stat,
                    tx.ctx.ruleset.target(src.risk_check.difficulty), 0,
                    {"item": src.id, "target": pc.hero, "risk_only": True}, system=True)


def _strike(tx: "Tx", pc: PendingCheck, success: bool) -> None:
    from pydantic import TypeAdapter

    from app.game.catalog import Op

    attacker = tx.pt.characters[pc.hero]
    target = tx.pt.characters.get(pc.context["target"])
    if not success or target is None or not target.alive:
        return
    atk = Attack.model_validate(pc.context["attack"])
    dmg = hit_damage(tx.ctx, attacker, atk, melee=bool(pc.context.get("melee", atk.range == 1)),
                     magic=bool(pc.context.get("magic")), crit=bool(pc.context.get("_crit")))
    if dmg > 0:
        deal_damage(tx, target, dmg, attacker.id, pc.context.get("origin", atk.name))
    ops = list(atk.on_hit) + [TypeAdapter(Op).validate_python(o) for o in pc.context.get("extra_ops", [])]
    if ops:
        apply_ops(tx, ops, attacker, target, pc.context.get("origin", atk.name))


register_check_kind("attack", _attack_cont)
