"""Campaign metadata, copy and delete (G0.4, ADR-0010; storage level 3).

Deleting a campaign removes everything of that campaign (snapshot, history, fog, dice, events,
saves, metadata) and nothing else: hardware profiles, devices and settings are the computer's.
"""

from __future__ import annotations

import json

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.services.commands import new_id
from app.storage.db import (
    AdventureSaveRow, CampaignMetaRow, CommandRow, DiceRollRow, EventExecutionRow, FogMaskRow, SaveRow, SessionRow,
    utcnow,
)

MODES = ("adventure", "table", "sandbox")


def create_meta(db: Session, session_id: str, mode: str, scenario_id: str | None = None,
                profile_id: str | None = None) -> CampaignMetaRow:
    now = utcnow()
    row = CampaignMetaRow(session_id=session_id, mode=mode, scenario_id=scenario_id,
                          projection_profile_id=profile_id, created_at=now, last_played_at=now)
    db.add(row)
    return row


def ensure_meta(db: Session, session_id: str) -> CampaignMetaRow:
    """Campaigns created by an older build between migrations get a row on first use."""
    row = db.get(CampaignMetaRow, session_id)
    if row is None:
        s = db.get(SessionRow, session_id)
        adv = json.loads(s.state_json).get("adventure") if s else None
        row = create_meta(db, session_id, "adventure" if adv else "table", adv.get("scenario_id") if adv else None)
    return row


def touch(db: Session, session_id: str) -> None:
    ensure_meta(db, session_id).last_played_at = utcnow()


def describe(db: Session) -> list[dict]:
    out = []
    for r in db.scalars(select(SessionRow)).all():
        st = json.loads(r.state_json)
        m = ensure_meta(db, r.id)
        out.append({"id": r.id, "name": st.get("name", r.id), "revision": r.revision,
                    "adventure": st.get("adventure") is not None, "mode": m.mode, "scenario_id": m.scenario_id,
                    "projection_profile_id": m.projection_profile_id, "created_at": m.created_at,
                    "last_played_at": m.last_played_at})
    db.commit()
    return out


def copy(db: Session, session_id: str, name: str) -> str:
    """A new independent campaign: current state, current fog masks and saves. Command history,
    dice and event logs are not copied (they describe what happened in the original)."""
    src = db.get(SessionRow, session_id)
    meta = ensure_meta(db, session_id)
    new = new_id()[:12]
    state = json.loads(src.state_json)
    state["name"] = name
    db.add(SessionRow(id=new, revision=src.revision, state_json=json.dumps(state, ensure_ascii=False)))
    for f in db.scalars(select(FogMaskRow).where(FogMaskRow.session_id == session_id)).all():
        db.add(FogMaskRow(session_id=new, scene_id=f.scene_id, version=f.version, png=f.png))
    for s in db.scalars(select(SaveRow).where(SaveRow.session_id == session_id)).all():
        db.add(SaveRow(id=new_id()[:16], session_id=new, kind=s.kind, slot=s.slot, label=s.label, schema=s.schema,
                       state_json=s.state_json, fog_json=s.fog_json, created_at=s.created_at))
    m = create_meta(db, new, meta.mode, meta.scenario_id, meta.projection_profile_id)
    m.last_setup_json = meta.last_setup_json
    return new


def remove(db: Session, session_id: str) -> None:
    for model in (CommandRow, FogMaskRow, DiceRollRow, EventExecutionRow, SaveRow, AdventureSaveRow):
        db.execute(delete(model).where(model.session_id == session_id))
    db.execute(delete(CampaignMetaRow).where(CampaignMetaRow.session_id == session_id))
    db.execute(delete(SessionRow).where(SessionRow.id == session_id))
