"""Hardware profiles and the active profile (G0.3, ADR-0010 clarification 1).

Calibration lives only in `projection_profiles`; campaign snapshots do not carry it. The
**active** profile belongs to the running server (not to a campaign, not to a save) and is
injected into every loaded SessionState as `projection`, so the GM and /display DTOs are
unchanged.

Priority when a campaign starts (activation, creation, server start):
    explicit choice -> campaign profile -> global default (settings) -> built-in default.
An explicit choice today is projection.load_profile / save_profile in the GM calibration tab;
the session-setup screen (G0.6) will add one more.
"""

from __future__ import annotations

import threading

from sqlalchemy.orm import Session

from app.domain.state import ProjectionProfile
from app.services import settings as settings_svc
from app.storage.db import CampaignMetaRow, ProjectionProfileRow, utcnow

BUILTIN_ID = "default"
GEOMETRY = ("table_w_mm", "table_h_mm", "output_w_px", "output_h_px", "corners_px")


def same_geometry(a: ProjectionProfile, b: ProjectionProfile) -> bool:
    return all(getattr(a, f) == getattr(b, f) for f in GEOMETRY)


def get(db: Session, pid: str | None) -> ProjectionProfile | None:
    """A stored profile; the built-in default when id 'default' has no row of its own."""
    if pid is None:
        return None
    row = db.get(ProjectionProfileRow, pid)
    if row is not None:
        return ProjectionProfile.model_validate_json(row.profile_json).model_copy(update={"id": row.id, "name": row.name})
    return ProjectionProfile() if pid == BUILTIN_ID else None


def store(db: Session, p: ProjectionProfile) -> None:
    """Create or update the profile row with this id (the built-in default becomes a row on first edit)."""
    row = db.get(ProjectionProfileRow, p.id)
    if row is None:
        db.add(ProjectionProfileRow(id=p.id, name=p.name, profile_json=p.model_dump_json(), updated_at=utcnow()))
    else:
        row.name, row.profile_json, row.updated_at = p.name, p.model_dump_json(), utcnow()


def link_campaign(db: Session, session_id: str, pid: str | None) -> None:
    meta = db.get(CampaignMetaRow, session_id)
    if meta is not None:
        meta.projection_profile_id = pid


class Hardware:
    """Holds the active profile id of this server process."""

    def __init__(self) -> None:
        self._active: str = BUILTIN_ID
        self._lock = threading.Lock()

    @property
    def active_id(self) -> str:
        return self._active

    def set_active(self, pid: str) -> None:
        with self._lock:
            self._active = pid

    def active(self, db: Session) -> ProjectionProfile:
        return get(db, self._active) or ProjectionProfile()

    def resolve(self, db: Session, session_id: str, explicit: str | None = None) -> str:
        """Pick the active profile by the priority chain and make it active."""
        meta = db.get(CampaignMetaRow, session_id)
        default = settings_svc.load(db).hardware.default_profile_id
        for pid in (explicit, meta.projection_profile_id if meta else None, default):
            if pid and get(db, pid) is not None:
                self.set_active(pid)
                return pid
        self.set_active(BUILTIN_ID)
        return BUILTIN_ID
