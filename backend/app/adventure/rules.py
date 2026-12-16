"""Follow-up E4 (experimental): rules profiles, the GM request queue and physical dice for G1 checks.

A profile is a small versioned POLICY over what the engine already does; it adds no mechanics and
holds no script. It is copied into the session when the campaign is created (`SessionState.rules`)
and a running session never re-reads the registry, so a later profile version cannot change a game
silently. A campaign without a profile behaves exactly as before: digital dice, actions at once.

Supported:
- checks: digital (server RNG, the old path) | physical (two raw d6 faces typed in) | mixed (either);
- roll_entry: who may type the faces — the acting hero (its phone or the shared player screen) and/or
  the GM; the host capability is NOT a roll authority;
- actions: auto | gm_approval (player CHOICES become requests the GM accepts/rejects/asks about);
  item use/give stay immediate in every profile; a profile that needs a GM is refused for a game
  created without one.
Not supported (honestly): manual adjudication of an outcome, GM-assigned ad-hoc checks, roll
timeouts, other dice than the G1 2d6, M1 table dice under a profile (M1 keeps its own manual roll).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.adventure import engine
from app.adventure.engine import STAT_NAMES
from app.domain.dice import RollRequest, RollResult, roll_values
from app.domain.state import ID, PendingRoll, PlayerRequest, RulesProfile, SessionState
from app.services.commands import Ctx, Rejected, new_id
from app.storage.db import utcnow

PROFILE_REF = r"^[a-z_]{1,32}@[0-9]{1,3}$"

PROFILES: dict[str, RulesProfile] = {p.id + "@" + str(p.version): p for p in (
    RulesProfile(id="standard", version=1),  # = the behaviour without a profile
    RulesProfile(id="table_dice", version=1, checks="physical", roll_entry=["actor", "gm"]),
    RulesProfile(id="mixed_dice", version=1, checks="mixed", roll_entry=["actor", "gm"]),
    RulesProfile(id="gm_table", version=1, actions="gm_approval", requires_gm=True, roll_entry=["gm"]),
    RulesProfile(id="gm_table_dice", version=1, checks="physical", actions="gm_approval", requires_gm=True,
                 roll_entry=["gm"]),
)}

MAX_OPEN = 10
KEEP = 40


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


def pin(ref: str | None, with_gm: bool, current: RulesProfile | None, running: bool) -> RulesProfile | None:
    """The profile a starting adventure gets. No ref = keep what the campaign has (None for old ones)."""
    if ref is None:
        return current
    prof = PROFILES.get(ref)
    if prof is None:
        raise Rejected("unknown_rules", "Такого профиля правил нет")
    if prof.requires_gm and not with_gm:
        raise Rejected("needs_gm", "Этот профиль правил требует мастера, а игра создана без него")
    new = prof.model_copy(update={"with_gm": with_gm})
    if running and current is not None and current != new:
        raise Rejected("rules_pinned", "Профиль правил идущей игры не меняется: начните новую кампанию")
    return new


def needs_approval(ctx: Ctx, s: SessionState) -> bool:
    return s.rules is not None and s.rules.actions == "gm_approval" and ctx.principal.role in ("player", "hero")


def physical(s: SessionState) -> bool:
    return s.rules is not None and s.rules.checks in ("physical", "mixed")


def no_pending(s: SessionState) -> None:
    if s.pending_roll is not None:
        raise Rejected("roll_pending", "Сначала нужно бросить кубики текущей проверки")


def _open(s: SessionState) -> list[PlayerRequest]:
    return [r for r in s.requests if r.status in ("pending", "clarify")]


def _add(s: SessionState, r: PlayerRequest) -> None:
    if len(_open(s)) >= MAX_OPEN:
        raise Rejected("queue_full", "У мастера уже много запросов — подождите ответа")
    s.requests.append(r)
    while len(s.requests) > KEEP:  # drop the oldest RESOLVED entry; open ones are never dropped
        old = next((x for x in s.requests if x.status in ("accepted", "rejected")), None)
        if old is None:
            break
        s.requests.remove(old)


def enqueue_choice(ctx: Ctx, s: SessionState, scn, node_id: str, choice_id: str, hero_id: str) -> str:
    """A player's choice under gm_approval: validated now (same checks as acting), applied later."""
    st = s.adventure
    try:
        engine.check_actor(scn, st, hero_id)
    except engine.EngineError as e:
        raise Rejected(e.code, e.message) from e
    if not any(c.id == choice_id for c in engine.available(scn, st)):
        raise Rejected("unknown_choice", "Это действие сейчас недоступно")
    if any(r.kind == "action" and r.hero_id == hero_id for r in _open(s)):
        raise Rejected("request_open", "Запрос этого героя уже ждёт мастера")
    rid = new_id()[:16]
    _add(s, PlayerRequest(id=rid, kind="action", hero_id=hero_id, by=ctx.principal.name,
                          by_device=ctx.principal.device_id, node_id=node_id,
                          action={"type": "adv.choose", "node_id": node_id, "choice_id": choice_id, "hero_id": hero_id},
                          created_revision=s.revision))
    ctx.data["request_id"] = rid
    return rid


def begin_check(ctx: Ctx, s: SessionState, scn, choice_id: str, hero_id: str) -> bool:
    """Physical/mixed profile: a choice WITH a check waits for dice; nothing else changes yet (the
    once-flag, effects and the turn are applied by the engine when the dice arrive)."""
    st = s.adventure
    c = next((x for x in engine.available(scn, st) if x.id == choice_id), None)
    if c is None or c.check is None:
        return False
    try:
        engine.check_actor(scn, st, hero_id)
    except engine.EngineError as e:
        raise Rejected(e.code, e.message) from e
    bonus = engine.check_bonus(scn, st, hero_id, c.check.stat)
    label = f"{scn.hero[hero_id].name}: {STAT_NAMES[c.check.stat]} против {c.check.dc}"
    s.pending_roll = PendingRoll(roll_id=new_id()[:16], node_id=st.node_id, choice_id=choice_id, hero_id=hero_id,
                                 label=label[:120], stat=c.check.stat, bonus=bonus, dc=c.check.dc,
                                 created_revision=s.revision, by=ctx.principal.name)
    ctx.data["roll_id"] = s.pending_roll.roll_id
    return True


def _authority(ctx: Ctx, s: SessionState, pr: PendingRoll) -> None:
    p, entry = ctx.principal, s.rules.roll_entry if s.rules else []
    if p.role == "gm" and "gm" in entry:
        return
    if "actor" in entry and (p.role == "player" or (p.role == "hero" and p.session_id == ctx.session_id
                                                    and p.hero_id == pr.hero_id)):
        return
    raise Rejected("not_roll_authority", "Этот бросок вводит другой участник")


def take_pending(ctx: Ctx, s: SessionState, roll_id: str) -> PendingRoll:
    pr = s.pending_roll
    if pr is None or pr.roll_id != roll_id:
        raise Rejected("no_pending_roll", "Этот бросок уже учтён или отменён")
    _authority(ctx, s, pr)
    if s.paused:
        raise Rejected("paused", "Игра на паузе")
    if s.adventure is None or s.adventure.node_id != pr.node_id:
        raise Rejected("stale", "Сцена уже сменилась")
    return pr


def fixed_roller(ctx: Ctx, s: SessionState, pr: PendingRoll, values: list[int], source: Literal["digital", "manual"],
                 publish):
    """The engine's roll callback answering with the given faces; the roll is recorded like every
    other roll (dice log + live event) with its source, so the raw faces stay auditable."""
    def roll(label: str, modifier: int) -> tuple[list[int], str]:
        if modifier != pr.bonus:  # the bonus cannot change while the roll waits (actions are blocked)
            raise Rejected("stale", "Бонус проверки изменился — проверка отменена")
        r = RollResult(id=pr.roll_id, sides=6, count=2, modifier=modifier, values=values,
                       total=sum(values) + modifier, source=source, visibility="public", label=label[:60],
                       initiator=ctx.principal.name, created_at=utcnow())
        publish(ctx, s, r)
        return list(values), pr.roll_id
    return roll


def digital_values(ctx: Ctx, bonus: int) -> list[int]:
    return roll_values(RollRequest(sides=6, count=2, modifier=bonus, label="2d6"), ctx.rng)


# --- payloads ----------------------------------------------------------------------------------

class RollSubmit(_P):
    roll_id: str = Field(pattern=ID)
    # exactly the two faces of the G1 2d6; strict: no "6", no true, no 2.0 — only integers 1..6
    values: list[Annotated[int, Field(strict=True, ge=1, le=6)]] = Field(min_length=2, max_length=2)


class RollRef(_P):
    roll_id: str = Field(pattern=ID)


class NarrativeRequest(_P):
    text: str = Field(min_length=1, max_length=280)
    hero_id: str | None = Field(None, max_length=64)


class RequestRef(_P):
    request_id: str = Field(pattern=ID)


class RequestAnswer(_P):
    request_id: str = Field(pattern=ID)
    note: str | None = Field(None, max_length=280)


def find_open(s: SessionState, rid: str) -> PlayerRequest:
    r = next((x for x in s.requests if x.id == rid), None)
    if r is None:
        raise Rejected("unknown_request", "Запрос не найден")
    if r.status not in ("pending", "clarify"):
        raise Rejected("already_resolved", "Мастер уже ответил на этот запрос")
    return r


def narrative(ctx: Ctx, s: SessionState, p: NarrativeRequest) -> None:
    if s.rules is None or not s.rules.with_gm:
        raise Rejected("no_gm", "В этой игре нет мастера, которому можно написать")
    hero = p.hero_id
    if ctx.principal.role == "hero":
        if ctx.principal.session_id != ctx.session_id:
            raise Rejected("not_your_hero", "Этот телефон из другой кампании")
        hero = ctx.principal.hero_id
    rid = new_id()[:16]
    _add(s, PlayerRequest(id=rid, kind="narrative", hero_id=hero, by=ctx.principal.name,
                          by_device=ctx.principal.device_id, text=" ".join(p.text.split())[:280],
                          node_id=s.adventure.node_id if s.adventure else None, created_revision=s.revision))
    ctx.data["request_id"] = rid


def mine(s: SessionState, hero_id: str) -> list[dict]:
    return [r.model_dump(mode="json", exclude={"by_device", "action"}) for r in s.requests if r.hero_id == hero_id]


def pending_public(s: SessionState) -> dict | None:
    pr = s.pending_roll
    if pr is None:
        return None
    return {"roll_id": pr.roll_id, "hero_id": pr.hero_id, "label": pr.label, "bonus": pr.bonus, "dc": pr.dc,
            "checks": s.rules.checks if s.rules else "digital", "roll_entry": s.rules.roll_entry if s.rules else []}
