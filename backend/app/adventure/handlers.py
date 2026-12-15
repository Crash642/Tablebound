"""Adventure commands (adv.*): each player action is one atomic, idempotent command (ADR-0008).

The pure engine decides; this module only applies its map changes through the shared
M1 action code, records check rolls like any other roll and persists save slots.
"""

from __future__ import annotations

import base64
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.adventure import engine
from app.adventure.engine import EngineError, Outcome
from app.adventure.scenario import Scenario, ScenarioError, load_scenario
from app.demo import DEMO_MAPS
from app.domain import fog
from app.domain.dice import RollRequest, RollResult, roll_values
from app.domain.state import ID, Region, SessionState, Token, Vec
from app.services.commands import Ctx, Rejected, Spec, new_id
from app.services.handlers import SceneCreate, _publish_roll, _scene, _token, apply_actions, make_scene
from app.storage.db import AdventureSaveRow, utcnow

PLAY = frozenset({"gm", "player"})
SLOTS = 3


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


def build_maps(ctx: Ctx, s: SessionState, scn: Scenario) -> None:
    """Scenario maps become ordinary scenes (ids = map keys). A restart reuses the scene so
    fog revisions keep growing and no client can mistake an old mask for the new one."""
    for m in scn.maps:
        cell = DEMO_MAPS[m.image].cell
        sc = s.scenes.get(m.id)
        if sc is None:
            sc = make_scene(ctx, s, SceneCreate(name=m.name, demo=m.image), scene_id=m.id)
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
    if p.node_id != st.node_id:
        raise Rejected("stale", "Сцена уже сменилась — экран обновлён")
    out = _engine(lambda: engine.choose(scn, st, p.choice_id, p.hero_id, _roller(ctx, s)))
    _apply(ctx, s, out)


class AdvUse(_P):
    hero_id: str = Field(max_length=64)
    item_id: str = Field(max_length=64)
    target_id: str | None = Field(None, max_length=64)


def adv_use(ctx: Ctx, s: SessionState, p: AdvUse) -> None:
    st, scn = _adv(s)
    _apply(ctx, s, _engine(lambda: engine.use_item(scn, st, p.hero_id, p.item_id, p.target_id)))


class AdvGive(_P):
    hero_id: str = Field(max_length=64)
    item_id: str = Field(max_length=64)
    to_id: str = Field(max_length=64)


def adv_give(ctx: Ctx, s: SessionState, p: AdvGive) -> None:
    st, scn = _adv(s)
    _engine(lambda: engine.give(scn, st, p.hero_id, p.item_id, p.to_id))


class Empty(_P):
    pass


def adv_recover(ctx: Ctx, s: SessionState, p: Empty) -> None:
    st, scn = _adv(s)
    _apply(ctx, s, _engine(lambda: engine.recover(scn, st)))


# --- save slots -----------------------------------------------------------------------------

class Slot(_P):
    slot: int = Field(ge=1, le=SLOTS)


def adv_save(ctx: Ctx, s: SessionState, p: Slot) -> None:
    st, scn = _adv(s)
    fogs = {sc.id: base64.b64encode(ctx.fog_png(sc)).decode() for sc in s.scenes.values()}
    label = f"{scn.node[st.node_id].title}"
    row = ctx.db.get(AdventureSaveRow, (ctx.session_id, p.slot))
    if row is None:
        row = AdventureSaveRow(session_id=ctx.session_id, slot=p.slot)
        ctx.db.add(row)
    row.label, row.state_json, row.fog_json, row.created_at = label, s.model_dump_json(), json.dumps(fogs), utcnow()
    ctx.data["slot"] = {"slot": p.slot, "label": label, "created_at": row.created_at}


# The room, not the save: calibration, the safety blackout (G1-02) and the fog rev floor (G1-07).
KEEP_ON_LOAD = ("revision", "projection", "blackout", "test_pattern", "fog_rev_floor")


def adv_load(ctx: Ctx, s: SessionState, p: Slot) -> None:
    row = ctx.db.get(AdventureSaveRow, (ctx.session_id, p.slot))
    if row is None:
        raise Rejected("empty_slot", "Слот пуст")
    saved = SessionState.model_validate_json(row.state_json)
    if saved.adventure is None:
        raise Rejected("bad_save", "В слоте нет приключения")
    _scn(saved.adventure.scenario_id)
    fogs: dict[str, str] = json.loads(row.fog_json)
    floor = max([s.fog_rev_floor, *(sc.fog.rev for sc in s.scenes.values())])
    for sid in set(s.scenes) - set(saved.scenes):
        ctx.fog_drop_scene(sid)
    for f in SessionState.model_fields:
        if f not in KEEP_ON_LOAD:
            setattr(s, f, getattr(saved, f))
    for sid, sc in s.scenes.items():
        # Fog revisions only grow, also for a scene the load brings back after it was dropped:
        # a client must never reuse a mask cached under the same (scene, rev).
        sc.fog.rev = max(sc.fog.rev, floor)
        if sid in fogs:
            ctx.fog_commit(sc, base64.b64decode(fogs[sid]))
        else:
            sc.fog.rev += 1
        sc.fog.closed_rev = sc.fog.rev  # a load may hide anything
    s.fog_rev_floor = max([floor, *(sc.fog.rev for sc in s.scenes.values())])
    ctx.data["slot"] = {"slot": p.slot, "label": row.label}


def list_saves(db, session_id: str) -> list[dict]:
    rows = db.query(AdventureSaveRow).filter(AdventureSaveRow.session_id == session_id).all()
    by = {r.slot: {"slot": r.slot, "label": r.label, "created_at": r.created_at} for r in rows}
    return [by.get(i, {"slot": i, "label": None, "created_at": None}) for i in range(1, SLOTS + 1)]


ADVENTURE_HANDLERS: dict[str, Spec] = {
    "adv.start": Spec(AdvStart, adv_start, PLAY),
    # Player intents must name the state they were made on (G1-04): a click from before a
    # restart/load/other tab gets 409 instead of acting in a game the player did not see.
    "adv.choose": Spec(AdvChoose, adv_choose, PLAY, observed=True),
    "adv.use": Spec(AdvUse, adv_use, PLAY, observed=True),
    "adv.give": Spec(AdvGive, adv_give, PLAY, observed=True),
    "adv.recover": Spec(Empty, adv_recover, PLAY, observed=True),
    "adv.save": Spec(Slot, adv_save, PLAY),
    "adv.load": Spec(Slot, adv_load, PLAY, observed=True),
}
