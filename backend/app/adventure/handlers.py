"""Adventure commands (adv.*): each player action is one atomic, idempotent command (ADR-0008).

The pure engine decides; this module only applies its map changes through the shared
M1 action code, records check rolls like any other roll and persists save slots.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.adventure import engine, rules
from app.adventure.engine import EngineError, Outcome
from app.adventure.scenario import (
    CURRENT_LOCK, Scenario, ScenarioError, load_scenario, map_geometry, scenario_lock,
)
from app.domain import fog
from app.domain.dice import RollRequest, RollResult, roll_values
from app.domain.state import ID, Region, SessionState, Token, Vec
from app.services import saves
from app.storage.db import utcnow
from app.services.commands import Ctx, Rejected, Spec, new_id
from app.services.handlers import SceneCreate, _publish_roll, _scene, _token, apply_actions, make_scene

PLAY = frozenset({"gm", "player"})
ACT = frozenset({"gm", "player", "hero"})  # follow-up E3: a hero phone acts for its own hero only


def _actor(ctx: Ctx, s: SessionState, hero_id: str) -> None:
    """Player actions: a paused session takes none; a hero phone acts only for the hero and the
    campaign its seat is bound to (decided by the server, never by the payload)."""
    if s.paused:
        raise Rejected("paused", "Игра на паузе")
    p = ctx.principal
    if p.role == "hero" and (p.session_id != ctx.session_id or p.hero_id != hero_id):
        raise Rejected("not_your_hero", "Этот телефон управляет другим героем")


def _host(ctx: Ctx) -> None:
    p = ctx.principal
    if p.role == "hero" and (not p.host or p.session_id != ctx.session_id):
        raise Rejected("not_host", "Только у хоста есть управление сессией")
SLOTS = 3  # = saves.MANUAL_SLOTS


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


def _scn(scenario_id: str) -> Scenario:
    try:
        return load_scenario(scenario_id)
    except ScenarioError as e:
        raise Rejected("bad_scenario", str(e)) from e


def _adv(s: SessionState):
    if s.adventure is None:
        raise Rejected("no_adventure", "Приключение не начато")
    return s.adventure, _scn(s.adventure.scenario_id)


def _apply(ctx: Ctx, s: SessionState, out: Outcome) -> None:
    for kind, op in out.ops:
        if kind == "action":
            apply_actions(ctx, s, [op])
        else:  # place a token (cells -> map px of that scene)
            sc = _scene(s, op.map)
            t = _token(sc, op.token)
            c = sc.grid.map_cell_px
            t.pos_map_px = Vec(x=op.x * c, y=op.y * c)
    if s.published_scene_id is not None:
        s.working_scene_id = s.published_scene_id


def _roller(ctx: Ctx, s: SessionState):
    def roll(label: str, modifier: int) -> tuple[list[int], str]:
        req = RollRequest(sides=6, count=2, modifier=modifier, label=label[:60])
        values = roll_values(req, ctx.rng)
        r = RollResult(id=new_id(), sides=6, count=2, modifier=modifier, values=values, total=sum(values) + modifier,
                       source="digital", visibility="public", label=req.label, initiator=ctx.principal.name,
                       created_at=utcnow())
        _publish_roll(ctx, s, r)  # stored with the command: a retry returns the same dice
        return values, r.id
    return roll


def _engine(fn):
    try:
        return fn()
    except EngineError as e:
        raise Rejected(e.code, e.message) from e


# --- start --------------------------------------------------------------------------------

class AdvStart(_P):
    scenario: str = Field(pattern=ID)
    mode: Literal["turns", "free"] = "turns"
    # follow-up E4: an explicit rules profile ("table_dice@1"); absent = keep the campaign's (none)
    rules: str | None = Field(None, pattern=rules.PROFILE_REF)
    with_gm: bool = False


def build_maps(ctx: Ctx, s: SessionState, scn: Scenario) -> None:
    """Scenario maps become ordinary scenes (ids = map keys). A restart reuses the scene so
    fog revisions keep growing and no client can mistake an old mask for the new one."""
    for m in scn.maps:
        token = CURRENT_LOCK.set(s.content_lock)
        try:
            geom, why = map_geometry(m)
        finally:
            CURRENT_LOCK.reset(token)
        if geom is None:  # e.g. the pinned pack version was removed: refuse, never substitute a map
            raise Rejected("map_unavailable", f"Карта «{m.name}» недоступна: {why}")
        cell = geom.cell
        sc = s.scenes.get(m.id)
        if sc is None:
            src = SceneCreate(name=m.name, demo=m.image) if m.image else None
            sc = make_scene(ctx, s, src or SceneCreate(name=m.name, library_ref=m.asset), scene_id=m.id)
        else:
            ctx.fog_commit(sc, fog.new_mask(sc.map_w_px, sc.map_h_px, revealed=False))
        sc.fog.enabled = True
        sc.regions = {k: Region(id=k, name=k, x_map_px=x0 * cell, y_map_px=y0 * cell,
                                w_map_px=(x1 - x0) * cell, h_map_px=(y1 - y0) * cell)
                      for k, (x0, y0, x1, y1) in m.regions.items()}
        sc.tokens = {k: Token(id=k, label=t.label, pos_map_px=Vec(x=t.x * cell, y=t.y * cell), size_mm=t.size,
                              color=t.color, hidden=t.hidden)
                     for k, t in m.tokens.items()}
        for r in m.reveal:
            apply_actions(ctx, s, [_reveal(m.id, r)])


def _reveal(scene_id: str, region_id: str):
    from app.domain.state import ActRevealRegion
    return ActRevealRegion(type="fog.reveal_region", scene_id=scene_id, region_id=region_id)


def adv_start(ctx: Ctx, s: SessionState, p: AdvStart) -> None:
    scn = _scn(p.scenario)
    lock = scenario_lock(p.scenario)  # user scenarios: library versions pinned at publication
    if s.content_lock is not None and s.content_lock.source.startswith("tableset:"):
        # a free-table set campaign stays inside its set: a scenario cannot swap the lock under it
        raise Rejected("not_in_set", "В кампании набора нельзя запустить приключение")
    if s.content_lock is not None and (lock is None or lock.source != s.content_lock.source):
        # a campaign bound to one published scenario (incl. blind) keeps it: swapping would drop the
        # pins of scenes already on the table and lift blind protection (QA F1)
        raise Rejected("locked_campaign", "Кампания закреплена за своим приключением: начните новую кампанию")
    if lock is not None and s.content_lock is None and (s.scenes or s.adventure is not None):
        # EV-05: a published user scenario binds its campaign to pinned library versions. An
        # ordinary campaign that already has its own scenes/game is never rebound silently (that
        # would stop the GM's own uploads); the scenario starts in a new campaign instead.
        raise Rejected("needs_new_campaign", "Этот сценарий запускается в новой кампании")
    pinned = rules.pin(p.rules, p.with_gm, s.rules, running=s.adventure is not None)
    if lock is not None:
        s.content_lock = lock
    s.rules, s.pending_roll = pinned, None
    s.requests = []
    build_maps(ctx, s, scn)
    st, out = engine.start(scn, p.mode)
    s.adventure = st
    s.test_pattern = False  # blackout is never lifted here: only an explicit user action does (G1-02)
    _apply(ctx, s, out)


# --- actions --------------------------------------------------------------------------------

class AdvChoose(_P):
    node_id: str  # the node the player saw: a stale click cannot act in another scene
    choice_id: str = Field(max_length=64)
    hero_id: str = Field(max_length=64)


def adv_choose(ctx: Ctx, s: SessionState, p: AdvChoose) -> None:
    st, scn = _adv(s)
    _actor(ctx, s, p.hero_id)
    rules.no_pending(s)
    if p.node_id != st.node_id:
        raise Rejected("stale", "Сцена уже сменилась — экран обновлён")
    if rules.needs_approval(ctx, s):  # E4 gm_approval: the choice waits for the GM
        rules.enqueue_choice(ctx, s, scn, p.node_id, p.choice_id, p.hero_id)
        return
    _do_choose(ctx, s, st, scn, p.choice_id, p.hero_id)


def _do_choose(ctx: Ctx, s: SessionState, st, scn: Scenario, choice_id: str, hero_id: str) -> None:
    if rules.physical(s) and rules.begin_check(ctx, s, scn, choice_id, hero_id):
        return  # E4 physical/mixed dice: the check waits for the faces (adv.roll_submit)
    out = _engine(lambda: engine.choose(scn, st, choice_id, hero_id, _roller(ctx, s)))
    _apply(ctx, s, out)


class AdvUse(_P):
    hero_id: str = Field(max_length=64)
    item_id: str = Field(max_length=64)
    target_id: str | None = Field(None, max_length=64)


def adv_use(ctx: Ctx, s: SessionState, p: AdvUse) -> None:
    st, scn = _adv(s)
    _actor(ctx, s, p.hero_id)
    rules.no_pending(s)
    _apply(ctx, s, _engine(lambda: engine.use_item(scn, st, p.hero_id, p.item_id, p.target_id)))


class AdvGive(_P):
    hero_id: str = Field(max_length=64)
    item_id: str = Field(max_length=64)
    to_id: str = Field(max_length=64)


def adv_give(ctx: Ctx, s: SessionState, p: AdvGive) -> None:
    st, scn = _adv(s)
    _actor(ctx, s, p.hero_id)
    rules.no_pending(s)
    _engine(lambda: engine.give(scn, st, p.hero_id, p.item_id, p.to_id))


class Empty(_P):
    pass


def adv_recover(ctx: Ctx, s: SessionState, p: Empty) -> None:
    st, scn = _adv(s)
    if s.paused:
        raise Rejected("paused", "Игра на паузе")
    rules.no_pending(s)
    if ctx.principal.role == "hero" and ctx.principal.session_id != ctx.session_id:
        raise Rejected("not_your_hero", "Этот телефон из другой кампании")
    _apply(ctx, s, _engine(lambda: engine.recover(scn, st)))


# --- save slots (stored in the shared saves since schema 3, app.services.saves) ------------

class Slot(_P):
    slot: int = Field(ge=1, le=SLOTS)


def adv_save(ctx: Ctx, s: SessionState, p: Slot) -> None:
    _host(ctx)
    st, scn = _adv(s)
    row = saves.write(ctx, s, "manual", p.slot, scn.node[st.node_id].title)
    ctx.data["slot"] = {"slot": p.slot, "label": row.label, "created_at": row.created_at}


# Kept for reference: the room and safety fields a load never changes (see app.services.saves).
KEEP_ON_LOAD = saves.KEEP_ON_LOAD


def adv_load(ctx: Ctx, s: SessionState, p: Slot) -> None:
    _host(ctx)
    row = saves.slot_row(ctx.db, ctx.session_id, p.slot)
    if row is None:
        raise Rejected("empty_slot", "Слот пуст")
    saved = SessionState.model_validate_json(row.state_json)
    if saved.adventure is None:
        raise Rejected("bad_save", "В слоте нет приключения")
    _scn(saved.adventure.scenario_id)
    saves.restore(ctx, s, row)
    ctx.data["slot"] = {"slot": p.slot, "label": row.label}


def list_saves(db, session_id: str) -> list[dict]:
    """The G1 view of the manual slots (GET /adventure/saves), unchanged since schema 2."""
    return [{"slot": r["slot"], "label": r["label"], "created_at": r["created_at"]}
            for r in saves.listing(db, session_id)["manual"]]


class Pause(_P):
    on: bool


def session_pause(ctx: Ctx, s: SessionState, p: Pause) -> None:
    """Follow-up E3: pause/resume (PC or host phone). Blocks new player actions only."""
    _host(ctx)
    s.paused = p.on


# --- follow-up E4: dice for a waiting check, the GM request queue ------------------------------

def adv_roll_submit(ctx: Ctx, s: SessionState, p: rules.RollSubmit) -> None:
    """Two raw faces of physical dice for exactly the waiting roll; bonus, DC and the double-six /
    double-one outcomes are the server's. Applied once: the roll is cleared in the same command."""
    st, scn = _adv(s)
    if not rules.physical(s):
        raise Rejected("digital_rules", "В этой игре кубики бросает программа")
    pr = rules.take_pending(ctx, s, p.roll_id)
    _resolve_roll(ctx, s, st, scn, pr, list(p.values), "manual")


def adv_roll_digital(ctx: Ctx, s: SessionState, p: rules.RollRef) -> None:
    """Mixed profile: the waiting roll is thrown by the server RNG instead."""
    st, scn = _adv(s)
    if s.rules is None or s.rules.checks != "mixed":
        raise Rejected("physical_only", "В этой игре бросают настоящие кубики")
    pr = rules.take_pending(ctx, s, p.roll_id)
    _resolve_roll(ctx, s, st, scn, pr, rules.digital_values(ctx, pr.bonus), "digital")


def _resolve_roll(ctx: Ctx, s: SessionState, st, scn: Scenario, pr, values: list[int], source) -> None:
    s.pending_roll = None
    roller = rules.fixed_roller(ctx, s, pr, values, source, _publish_roll)
    _apply(ctx, s, _engine(lambda: engine.choose(scn, st, pr.choice_id, pr.hero_id, roller)))


def adv_roll_cancel(ctx: Ctx, s: SessionState, p: rules.RollRef) -> None:
    """The waiting check is dropped without any effect (the choice stays available)."""
    rules.take_pending(ctx, s, p.roll_id)
    s.pending_roll = None


def adv_request(ctx: Ctx, s: SessionState, p: rules.NarrativeRequest) -> None:
    rules.narrative(ctx, s, p)


def queue_accept(ctx: Ctx, s: SessionState, p: rules.RequestRef) -> None:
    """The GM accepts: the stored, already validated action runs through the normal engine path in
    THIS command (all-or-nothing). A request made on another scene is refused, never re-targeted."""
    r = rules.find_open(s, p.request_id)
    if r.kind == "action":
        st, scn = _adv(s)
        rules.no_pending(s)
        a = r.action or {}
        if a.get("node_id") != st.node_id:
            raise Rejected("stale_request", "Запрос сделан в другой сцене: отклоните его")
        _do_choose(ctx, s, st, scn, a["choice_id"], a["hero_id"])
    r.status, r.resolved_revision = "accepted", s.revision


def queue_reject(ctx: Ctx, s: SessionState, p: rules.RequestAnswer) -> None:
    r = rules.find_open(s, p.request_id)
    r.status, r.note, r.resolved_revision = "rejected", p.note, s.revision


def queue_clarify(ctx: Ctx, s: SessionState, p: rules.RequestAnswer) -> None:
    r = rules.find_open(s, p.request_id)
    if not p.note:
        raise Rejected("note_required", "Напишите, что уточнить")
    r.status, r.note = "clarify", p.note


ADVENTURE_HANDLERS: dict[str, Spec] = {
    "adv.start": Spec(AdvStart, adv_start, PLAY),
    "session.pause": Spec(Pause, session_pause, ACT),
    # Player intents must name the state they were made on (G1-04): a click from before a
    # restart/load/other tab gets 409 instead of acting in a game the player did not see.
    "adv.choose": Spec(AdvChoose, adv_choose, ACT, observed=True),
    "adv.use": Spec(AdvUse, adv_use, ACT, observed=True),
    "adv.give": Spec(AdvGive, adv_give, ACT, observed=True),
    "adv.recover": Spec(Empty, adv_recover, ACT, observed=True),
    "adv.save": Spec(Slot, adv_save, ACT),
    "adv.load": Spec(Slot, adv_load, ACT, observed=True),
    "adv.roll_submit": Spec(rules.RollSubmit, adv_roll_submit, ACT),
    "adv.roll_digital": Spec(rules.RollRef, adv_roll_digital, ACT),
    "adv.roll_cancel": Spec(rules.RollRef, adv_roll_cancel, ACT),
    "adv.request": Spec(rules.NarrativeRequest, adv_request, ACT),
    "queue.accept": Spec(rules.RequestRef, queue_accept, frozenset({"gm"})),
    "queue.reject": Spec(rules.RequestAnswer, queue_reject, frozenset({"gm"})),
    "queue.clarify": Spec(rules.RequestAnswer, queue_clarify, frozenset({"gm"})),
}
