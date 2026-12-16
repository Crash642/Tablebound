"""Hardware profiles and the active profile (G0.3, ADR-0010 clarification 1).

Calibration lives only in `projection_profiles`; the table session snapshot does not carry it. The
**active** profile belongs to the running server and is injected into the loaded table SessionState as
`projection`, so the calibration page and /display DTOs carry it. It never changes game outcomes.

Priority at server start: explicit choice -> global default (settings) -> built-in default.
An explicit choice (projection.load_profile / save_profile on the calibration page) also becomes the
global default, so the calibration survives a restart.
"""

from __future__ import annotations

import threading

from sqlalchemy.orm import Session

from app.domain.state import ProjectionProfile
from app.services import settings as settings_svc
from app.storage.db import ProjectionProfileRow, utcnow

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


def make_default(db: Session, pid: str) -> None:
    """The computer's default profile (settings.hardware.default_profile_id)."""
    cur = settings_svc.load(db)
    if cur.hardware.default_profile_id != pid:
        cur.hardware.default_profile_id = pid
        settings_svc.store(db, cur)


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

    def resolve(self, db: Session, explicit: str | None = None) -> str:
        """Pick the active profile by the priority chain and make it active."""
        default = settings_svc.load(db).hardware.default_profile_id
        for pid in (explicit, default):
            if pid and get(db, pid) is not None:
                self.set_active(pid)
                return pid
        self.set_active(BUILTIN_ID)
        return BUILTIN_ID
