"""Session state (GM-trusted) and its public projection for the display.

All coordinates carry their space in the field name: *_mm = table space,
*_map_px = map (source image) space, *_px in ProjectionProfile = output device px.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Vec(Strict):
    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)


def _full_output(w: int, h: int) -> list[Vec]:
    return [Vec(x=0, y=0), Vec(x=w, y=0), Vec(x=w, y=h), Vec(x=0, y=h)]


class ProjectionProfile(Strict):
    """Table (mm) → projector (device px). Corners: TL, TR, BR, BL of the measured table rectangle."""

    id: str = "default"
    name: str = Field("Стол по умолчанию", max_length=80)
    table_w_mm: float = Field(900, gt=50, le=5000)
    table_h_mm: float = Field(500, gt=50, le=5000)
    output_w_px: int = Field(1920, ge=320, le=8192)
    output_h_px: int = Field(1080, ge=240, le=8192)
    corners_px: list[Vec] = Field(default_factory=lambda: _full_output(1920, 1080), min_length=4, max_length=4)
    # True only after a human measured the projected test pattern with a ruler.
    physically_verified: bool = False


class Grid(Strict):
    kind: Literal["square", "none"] = "square"
    map_cell_px: float = Field(70, gt=2, le=2000)
    origin_map_px: Vec = Field(default_factory=lambda: Vec(x=0, y=0))
    opacity: float = Field(0.5, ge=0, le=1)


class MapPlacement(Strict):
    scale_mode: Literal["true", "fit"] = "true"
    cell_mm: float = Field(25.4, gt=1, le=200)
    rotation: Literal[0, 90, 180, 270] = 0
    center_mm: Vec = Field(default_factory=lambda: Vec(x=450, y=250))
    anchor_map_px: Vec = Field(default_factory=lambda: Vec(x=0, y=0))


class Scene(Strict):
    id: str
    name: str = Field(max_length=80)
    map_url: str | None = None
    map_w_px: int = Field(gt=0)
    map_h_px: int = Field(gt=0)
    grid: Grid = Field(default_factory=Grid)
    placement: MapPlacement = Field(default_factory=MapPlacement)


class SessionState(Strict):
    revision: int = 0
    # Persisted server flag: the display stays dark until explicitly lifted.
    blackout: bool = True
    test_pattern: bool = False
    projection: ProjectionProfile = Field(default_factory=ProjectionProfile)
    scenes: dict[str, Scene] = Field(default_factory=dict)
    working_scene_id: str | None = None
    published_scene_id: str | None = None


class PublicState(Strict):
    """Everything the projector may know — and nothing else."""

    revision: int
    blackout: bool
    test_pattern: bool
    projection: ProjectionProfile
    scene: Scene | None


def public_view(s: SessionState) -> PublicState:
    scene = None
    if not s.blackout and s.published_scene_id is not None:
        scene = s.scenes.get(s.published_scene_id)
    return PublicState(
        revision=s.revision,
        blackout=s.blackout,
        test_pattern=s.test_pattern and not s.blackout,
        projection=s.projection,
        scene=scene,
    )
