"""Global application settings (ADR-0010: storage level 1, settings of the computer).

One typed document in `app_settings` under the key `settings`, with a schema version. Settings
belong to the computer, not to a campaign or playthrough: playing, saving or deleting never touches
them, and resetting them never touches game data. There are no save settings: a playthrough has exactly
one save written by "save and finish" (ADR-0012), no autosave.

Reading is forgiving (missing fields get defaults, an unreadable document falls back to defaults
and is reported in the log); writing is strict (unknown fields and out-of-range values are refused).
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.storage.db import AppSetting

log = logging.getLogger("tablebound.settings")

KEY = "settings"
SCHEMA = 1
ID = r"^[A-Za-z0-9_\-]{1,64}$"


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Audio(_S):
    master: float = Field(0.8, ge=0, le=1)
    music: float = Field(0.6, ge=0, le=1)
    ambience: float = Field(0.6, ge=0, le=1)
    sfx: float = Field(0.8, ge=0, le=1)
    voice: float = Field(0.8, ge=0, le=1)   # D1: level of prepared voiceover; whether it plays is a per-campaign choice
    muted: bool = False


class Motion(_S):
    dice_animation: bool = True
    reduced_motion: Literal["system", "on", "off"] = "system"


class HardwareSettings(_S):
    default_profile_id: str = Field("default", pattern=ID)
    projector_display_hint: str | None = Field(None, max_length=120)
    audio_output: Literal["game_window", "projector_window"] = "game_window"


class Gameplay(_S):
    """Shared display rules of the table (D19/D22): every screen and phone of this computer's games follows them."""
    show_moves: bool = True              # highlight the cells the active hero can reach (not fog, not the route)
    projector_correction: bool = False   # warp the table window with the saved calibration profile
    # D2: how strongly the play grid is drawn (two contours, never off); changes no coordinate, cell size or calibration
    grid_contrast: int = Field(75, ge=10, le=100)
    # D1/D2: how long the table highlights the start/destination cell of a PHYSICAL figure (not a turn timer)
    figure_highlight_s: Literal[3, 5, 10, 15, 30] = 10
    # D2-08: while a big event covers the table (narrative, transition, outcome) the grid may step aside; it comes
    # back with the same contrast, layout and calibration. Off by default: the grid is never hidden without a reason
    event_hide_grid: bool = False
    # the teller's words at the lower edge of the table window; without them the voice, the phones and the computer's own
    # screen still tell everything
    projector_text: bool = True
    # which dice an open roll of two d6 is thrown with on the shared screens: bone, stained oak, moonstone
    dice_look: Literal["bone", "wood", "magic"] = "bone"


def display_block(db: Session) -> dict[str, Any]:
    """What the play views carry so phones (which cannot read /api/settings) follow the same shared settings —
    the computer's language included (C-FTS-17: a phone speaks the table's language)."""
    s = load(db)
    return {**s.gameplay.model_dump(mode="json"), "language": s.language}


class Developer(_S):
    enabled: bool = False
    virtual_projector: bool = False
    diagnostics_overlay: bool = False


class AppSettings(_S):
    schema_: int = Field(SCHEMA, alias="schema")
    language: Literal["ru", "en"] = "ru"
    ui_scale: float = Field(1.0, ge=0.75, le=2.0)
    audio: Audio = Field(default_factory=Audio)
    motion: Motion = Field(default_factory=Motion)
    hardware: HardwareSettings = Field(default_factory=HardwareSettings)
    gameplay: Gameplay = Field(default_factory=Gameplay)
    developer: Developer = Field(default_factory=Developer)

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, populate_by_name=True)

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


# schema N -> N+1 upgrades of the stored document. Empty while only schema 1 exists; a future
# change of meaning adds a step here (adding a field with a default needs no step).
UPGRADES: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


REMOVED_KEYS = ("saves",)  # prototype autosave settings (removed with the slot saves, ADR-0012)


def upgrade(doc: dict[str, Any]) -> dict[str, Any]:
    doc = {k: v for k, v in doc.items() if k not in REMOVED_KEYS}
    v = doc.get("schema", SCHEMA)
    if not isinstance(v, int) or v > SCHEMA:
        raise ValueError(f"settings schema {v!r} is not supported by this version")
    while v < SCHEMA:
        doc = UPGRADES[v + 1](doc)
        v += 1
        doc["schema"] = v
    return doc


def parse(raw: str | None) -> AppSettings:
    if raw is None:
        return AppSettings()
    try:
        return AppSettings.model_validate(upgrade(json.loads(raw)))
    except (ValueError, ValidationError) as e:  # never block the app on a bad settings document
        log.warning("settings unreadable, defaults used: %s", e)
        return AppSettings()


def load(db: Session) -> AppSettings:
    row = db.get(AppSetting, KEY)
    return parse(row.value if row else None)


def store(db: Session, s: AppSettings) -> None:
    raw = json.dumps(s.dump(), ensure_ascii=False)
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=raw))
    else:
        row.value = raw
