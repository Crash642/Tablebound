"""Projection table session (ADR-0012: kept infrastructure for /display and Settings → Projector).

The table session is NOT a game: it carries the room's calibration (injected from the active hardware
profile), the blackout flag, the calibration test pattern and the dice-animation settings of the projector
window. The rules-v2 game state lives in app.game (playthroughs); the prototype world editor (scenes,
tokens, fog, regions, story, events) is gone from normal play.

Coordinate space is part of every field name: *_mm = table space, *_px in ProjectionProfile = output px.

Role views are the ONLY way state leaves the server for non-GM roles:
  gm      -> full state
  display -> public_view()
  remote  -> remote_view()  (a paired LAN device, services.auth: blackout only, no calibration data)
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

ID = r"^[A-Za-z0-9_\-]{1,64}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Vec(Strict):
    x: float = Field(allow_inf_nan=False, ge=-1e6, le=1e6)
    y: float = Field(allow_inf_nan=False, ge=-1e6, le=1e6)


def _full_output(w: int, h: int) -> list[Vec]:
    return [Vec(x=0, y=0), Vec(x=w, y=0), Vec(x=w, y=h), Vec(x=0, y=h)]


class ProjectionProfile(Strict):
    """Table (mm) -> projector (device px). Corners: TL, TR, BR, BL of the measured table rectangle."""

    id: str = "default"
    name: str = Field("Стол по умолчанию", max_length=80)
    table_w_mm: float = Field(900, gt=50, le=5000)
    table_h_mm: float = Field(500, gt=50, le=5000)
    output_w_px: int = Field(1920, ge=320, le=8192)
    output_h_px: int = Field(1080, ge=240, le=8192)
    corners_px: list[Vec] = Field(default_factory=lambda: _full_output(1920, 1080), min_length=4, max_length=4)
    # True only after a human measured the projected test pattern with a ruler.
    physically_verified: bool = False


class DiceSettings(Strict):
    animate: bool = True
    duration_s: float = Field(8, ge=2, le=60)


class SessionState(Strict):
    name: str = Field("Стол", max_length=80)
    revision: int = 0
    # Persisted server flag: the display stays dark until explicitly lifted.
    blackout: bool = True
    test_pattern: bool = False
    # The ACTIVE hardware profile, injected on every load (app.services.hardware); never stored in the
    # snapshot (snapshot_json).
    projection: ProjectionProfile = Field(default_factory=ProjectionProfile)
    dice: DiceSettings = Field(default_factory=DiceSettings)


def snapshot_json(s: SessionState) -> str:
    """What is persisted for the table session: everything but the room's calibration."""
    return s.model_dump_json(exclude={"projection"})


class PublicState(Strict):
    """Everything the projector may know — and nothing else. `scene` is always null here: the game map
    reaches the table through the rules-v2 table view (/api/v2/play), never through this session."""

    revision: int
    blackout: bool
    test_pattern: bool
    projection: ProjectionProfile
    scene: None = None
    dice: DiceSettings


def public_view(s: SessionState) -> PublicState:
    return PublicState(revision=s.revision, blackout=s.blackout, test_pattern=s.test_pattern and not s.blackout,
                       projection=s.projection, dice=s.dice)


class RemoteState(Strict):
    revision: int
    campaign: str
    blackout: bool


def remote_view(s: SessionState) -> RemoteState:
    return RemoteState(revision=s.revision, campaign=s.name, blackout=s.blackout)


def gm_view(s: SessionState) -> dict:
    return s.model_dump(mode="json")
