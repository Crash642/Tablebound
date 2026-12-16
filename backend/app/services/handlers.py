"""Commands of the projection table session: calibration (active hardware profile), blackout and the
calibration test pattern. Each mutates a deep copy of the state; raising Rejected discards the copy and
every write of the command (see CommandService). Prototype world-editor commands (scenes, tokens, fog,
regions, story, events, dice, adventure, saves) are removed (ADR-0012)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.domain.geometry import QuadError, projection_matrix
from app.domain.state import ID, ProjectionProfile, SessionState
from app.services import hardware
from app.services.commands import Ctx, Rejected, Spec, new_id


GM_REMOTE = frozenset({"gm", "remote"})


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Flag(_P):
    on: bool


class Name(_P):
    name: str = Field(min_length=1, max_length=80)


def _check_profile(p: ProjectionProfile) -> None:
    try:
        projection_matrix(p.table_w_mm, p.table_h_mm, p.output_w_px, p.output_h_px, [(c.x, c.y) for c in p.corners_px])
    except QuadError as e:
        raise Rejected(f"quad_{e.code}", "Неверные углы калибровки; сохранённый профиль не изменён") from e


# Calibration commands change the ACTIVE hardware profile (G0.3): a profile row in
# projection_profiles, never the session snapshot. The command still bumps the table session revision so
# open screens (GM calibration page, /display) get the new view.

def projection_set(ctx: Ctx, s: SessionState, p: ProjectionProfile) -> None:
    _check_profile(p)
    cur = s.projection
    changed = not hardware.same_geometry(p, cur)
    # Any geometric change invalidates a ruler check; the client cannot claim verification here.
    p.physically_verified = False if changed else cur.physically_verified
    p.id = cur.id  # edits the active profile; "save as" is projection.save_profile
    hardware.store(ctx.db, p)
    s.projection = p


class Verified(_P):
    verified: bool


def projection_mark_verified(ctx: Ctx, s: SessionState, p: Verified) -> None:
    s.projection.physically_verified = p.verified
    hardware.store(ctx.db, s.projection)


def _activate(ctx: Ctx, s: SessionState, prof: ProjectionProfile) -> None:
    """An explicit choice: it becomes the active profile and this computer's default (kept after restart)."""
    hardware.make_default(ctx.db, prof.id)
    ctx.on_commit.append(lambda: ctx.hw.set_active(prof.id))
    s.projection = prof


def projection_save_profile(ctx: Ctx, s: SessionState, p: Name) -> None:
    pid = s.projection.id if s.projection.id != hardware.BUILTIN_ID else new_id()[:12]
    prof = s.projection.model_copy(update={"id": pid, "name": p.name.strip()})
    hardware.store(ctx.db, prof)
    _activate(ctx, s, prof)
    ctx.data["profile_id"] = pid


class ProfileRef(_P):
    profile_id: str = Field(pattern=ID)


def projection_load_profile(ctx: Ctx, s: SessionState, p: ProfileRef) -> None:
    prof = hardware.get(ctx.db, p.profile_id)
    if prof is None:
        raise Rejected("unknown_profile", "Профиль не найден")
    _check_profile(prof)
    _activate(ctx, s, prof)


def blackout_set(ctx: Ctx, s: SessionState, p: Flag) -> None:
    s.blackout = p.on


def test_pattern_set(ctx: Ctx, s: SessionState, p: Flag) -> None:
    s.test_pattern = p.on


HANDLERS: dict[str, Spec] = {
    "projection.set": Spec(ProjectionProfile, projection_set),
    "projection.mark_verified": Spec(Verified, projection_mark_verified),
    "projection.save_profile": Spec(Name, projection_save_profile),
    "projection.load_profile": Spec(ProfileRef, projection_load_profile),
    "blackout.set": Spec(Flag, blackout_set, GM_REMOTE),
    "test_pattern.set": Spec(Flag, test_pattern_set),
}
