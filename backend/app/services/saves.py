"""Shared saves of every campaign (G0.8, ADR-0010 §4; storage level 4 in docs/G0_APP_SHELL.md).

Kinds: `manual` (numbered slots), `quick` (one per campaign), `auto` (a ring of the last N
periodic copies). A save holds a snapshot WITHOUT calibration plus the current fog masks.

Loading replaces the play state only. It keeps what belongs to the room and to safety
(ADR-0008, audits G1-02 and G1-07):
  - revision only grows; the active hardware profile, settings and the active campaign are
    outside the snapshot and are never touched;
  - blackout and the test pattern stay as they are now: a load never lifts a blackout;
  - fog revisions only grow (fog_rev_floor) and every restored mask counts as closing.
"""

from __future__ import annotations

import base64
import json
import logging
from datetime import datetime, timedelta, timezone

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.state import SessionState, snapshot_json
from app.services import settings as settings_svc
from app.services.commands import Ctx, Rejected, Spec, new_id
from app.storage.db import FogMaskRow, SaveRow, SessionRow, utcnow
from app.storage.migrations import LATEST

log = logging.getLogger("tablebound.saves")

MANUAL_SLOTS = 3
KEEP_ON_LOAD = ("revision", "projection", "blackout", "test_pattern", "fog_rev_floor", "paused", "rules")


def default_label(s: SessionState) -> str:
    if s.adventure is not None:
        from app.adventure.scenario import ScenarioError, load_scenario
        try:
            return load_scenario(s.adventure.scenario_id).node[s.adventure.node_id].title
        except (ScenarioError, KeyError):
            pass
    sc = s.scenes.get(s.published_scene_id or "") if s.published_scene_id else None
    return sc.name if sc else s.name


def _fogs(db: Session, session_id: str, s: SessionState) -> str:
    out = {}
    for sc in s.scenes.values():
        row = db.get(FogMaskRow, (session_id, sc.id, sc.fog.version))
        if row is not None:
            out[sc.id] = base64.b64encode(row.png).decode()
    return json.dumps(out)


def _write(db: Session, session_id: str, s: SessionState, kind: str, slot: int, label: str) -> SaveRow:
    state_json, fog_json = snapshot_json(s), _fogs(db, session_id, s)  # read before a new row is pending
    row = None
    if kind in ("manual", "quick"):  # one row per slot / one quick save: overwritten in place
        row = db.scalar(select(SaveRow).where(SaveRow.session_id == session_id, SaveRow.kind == kind,
                                              SaveRow.slot == slot))
    if row is None:
        row = SaveRow(id=new_id()[:16], session_id=session_id, kind=kind, slot=slot)
    row.label, row.schema, row.created_at = label[:160], LATEST, utcnow()
    row.state_json, row.fog_json = state_json, fog_json
    db.add(row)
    return row


def write(ctx: Ctx, s: SessionState, kind: str, slot: int, label: str | None = None) -> SaveRow:
    """Within a command: the save sees exactly the committed state before this command."""
    if kind == "manual" and not 1 <= slot <= MANUAL_SLOTS:
        raise Rejected("bad_slot", "Нет такого слота")
    return _write(ctx.db, ctx.session_id, s, kind, slot if kind == "manual" else 0, label or default_label(s))


def restore(ctx: Ctx, s: SessionState, row: SaveRow) -> SessionState:
    """Replace the play state of `s` by the save, keeping room, safety and fog contracts."""
    raw = json.loads(row.state_json)
    if "projection" in raw:  # schema < 3: the copy of calibration in old saves is ignored
        log.info("save %s: built-in calibration of an old save ignored (G0.3)", row.id)
    saved = SessionState.model_validate(raw)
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
    return saved


def find(db: Session, session_id: str, save_id: str) -> SaveRow:
    row = db.get(SaveRow, save_id)
    if row is None or row.session_id != session_id:  # never another campaign's save
        raise Rejected("unknown_save", "Сохранение не найдено")
    return row


def slot_row(db: Session, session_id: str, slot: int) -> SaveRow | None:
    return db.scalar(select(SaveRow).where(SaveRow.session_id == session_id, SaveRow.kind == "manual",
                                           SaveRow.slot == slot))


def listing(db: Session, session_id: str) -> dict:
    rows = db.scalars(select(SaveRow).where(SaveRow.session_id == session_id)
                      .order_by(SaveRow.created_at.desc())).all()
    item = lambda r: {"id": r.id, "kind": r.kind, "slot": r.slot, "label": r.label, "created_at": r.created_at}  # noqa: E731
    by_slot = {r.slot: item(r) for r in rows if r.kind == "manual"}
    return {
        "manual": [by_slot.get(i, {"id": None, "kind": "manual", "slot": i, "label": None, "created_at": None})
                   for i in range(1, MANUAL_SLOTS + 1)],
        "quick": next((item(r) for r in rows if r.kind == "quick"), None),
        "auto": [item(r) for r in rows if r.kind == "auto"],
    }


def autosave_if_due(sm: sessionmaker[Session], session_id: str, now: datetime | None = None) -> str | None:
    """Autosave ring: a copy every `autosave_every_min` minutes of play, the last `autosave_keep`
    kept. Called after a committed command, so an idle campaign makes no copies. Not a command:
    it does not change the revision. Returns the new save id or None."""
    now = now or datetime.now(timezone.utc)
    with sm() as db:
        cfg = settings_svc.load(db).saves
        if cfg.autosave_every_min == 0:
            return None
        last = db.scalar(select(SaveRow.created_at).where(SaveRow.session_id == session_id, SaveRow.kind == "auto")
                         .order_by(SaveRow.created_at.desc()).limit(1))
        if last is not None and now - datetime.fromisoformat(last) < timedelta(minutes=cfg.autosave_every_min):
            return None
        srow = db.get(SessionRow, session_id)
        if srow is None:
            return None
        s = SessionState.model_validate_json(srow.state_json)
        row = _write(db, session_id, s, "auto", 0, default_label(s))
        row.created_at = now.isoformat(timespec="milliseconds")
        db.flush()
        old = db.scalars(select(SaveRow.id).where(SaveRow.session_id == session_id, SaveRow.kind == "auto")
                         .order_by(SaveRow.created_at.desc()).offset(cfg.autosave_keep)).all()
        if old:
            db.execute(delete(SaveRow).where(SaveRow.id.in_(old)))
        db.commit()
        return row.id


# --- commands (GM; the adventure's own adv.save / adv.load stay for players) ------------------

class _P(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class SaveWrite(_P):
    kind: Literal["manual", "quick"]
    slot: int = Field(0, ge=0, le=MANUAL_SLOTS)  # manual only
    label: str | None = Field(None, min_length=1, max_length=160)


class SaveLoad(_P):
    save_id: str = Field(pattern=r"^[A-Za-z0-9_\-]{1,64}$")


def save_write(ctx: Ctx, s: SessionState, p: SaveWrite) -> None:
    row = write(ctx, s, p.kind, p.slot, p.label)
    ctx.data["save"] = {"id": row.id, "kind": row.kind, "slot": row.slot, "label": row.label,
                        "created_at": row.created_at}


def save_load(ctx: Ctx, s: SessionState, p: SaveLoad) -> None:
    row = find(ctx.db, ctx.session_id, p.save_id)
    restore(ctx, s, row)
    ctx.data["save"] = {"id": row.id, "kind": row.kind, "label": row.label}


SAVE_HANDLERS: dict[str, Spec] = {
    "save.write": Spec(SaveWrite, save_write),
    # The GM must name the state they decided on: a load from a stale screen is refused (409).
    "save.load": Spec(SaveLoad, save_load, observed=True),
}
