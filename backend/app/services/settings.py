"""Global application settings (ADR-0010: storage level 1, settings of the computer).

One typed document in `app_settings` under the key `settings`, with a schema version. Settings
belong to the computer, not to a campaign or playthrough: playing, saving or deleting never touches
them, and resetting them never touches game data. There are no save settings: a playthrough has exactly
one save written by "save and finish" (ADR-0012), no autosave.

Reading is forgiving (missing fields get defaults, a field this version does not know or cannot read is left
out on its own, an unreadable document falls back to defaults; all of it is reported in the log); writing is
strict (unknown fields and out-of-range values are refused).

B5.2: builds before it are not that forgiving: one field they do not know throws the whole document away, the
volume and the calibration with it. Fields that came after B5 are therefore kept in a document of their own
(`LATER`); an earlier build on the same data reads the one it knows and leaves the other alone.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy.orm import Session

from app.storage.db import AppSetting

log = logging.getLogger("tablebound.settings")

KEY = "settings"
LATER_KEY = "settings.later"
# fields the builds up to B5 do not know: they never lie in the document those builds read
LATER: dict[str, tuple[str, ...]] = {"gameplay": ("dice_look", "projector_text_mode", "projector_text_size", "projector_text_back")}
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
    # the teller's words on the table window; without them the voice, the phones and the computer's own screen still tell
    # everything. `projector_text` is the word of the earlier builds (shown or not); the mode says it more closely:
    # auto = only what is not heard anyway, on a free edge; hide; always at the upper or at the lower edge
    projector_text: bool = True
    projector_text_mode: Literal["auto", "hide", "top", "bottom"] = "auto"
    projector_text_size: int = Field(100, ge=70, le=160)      # % of the usual letters
    projector_text_back: int = Field(72, ge=0, le=100)        # % of the ground behind them
    # which dice an open roll of two d6 is thrown with on the shared screens: bone, stained oak, moonstone
    dice_look: Literal["bone", "wood", "magic"] = "bone"

    @model_validator(mode="before")
    @classmethod
    def _one_word(cls, d: Any) -> Any:
        """The two fields of the text never disagree. An earlier build and an open page of one know only the first: what it
        says holds — hidden stays hidden, switched on again there is «auto» here."""
        if not isinstance(d, dict):
            return d
        said, mode = d.get("projector_text"), d.get("projector_text_mode", "auto")
        if said is None:
            return {**d, "projector_text": mode != "hide"}
        if said is False:
            return {**d, "projector_text_mode": "hide"}
        return {**d, "projector_text_mode": "auto"} if said is True and mode == "hide" else d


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


def _readable(doc: dict[str, Any]) -> AppSettings:
    """The document without the fields that cannot be read: each of them is left out on its own and named in the log."""
    doc = json.loads(json.dumps(doc))
    for _ in range(100):
        try:
            return AppSettings.model_validate(doc)
        except ValidationError as e:
            loc = [x for x in e.errors()[0]["loc"] if isinstance(x, str)]
            at = doc
            for k in loc[:-1]:
                at = at.get(k) if isinstance(at.get(k), dict) else {}
            if not loc or loc[-1] not in at:
                raise
            del at[loc[-1]]
            log.warning("setting %s is not readable by this version, left out", ".".join(loc))
    raise ValueError("too many unreadable fields")


def parse(raw: str | None, later: str | None = None) -> AppSettings:
    """`later`: the document of the newer fields. What the main document says itself is newer still: a build between the two
    (B5.1) keeps them there."""
    if raw is None and later is None:
        return AppSettings()
    try:
        doc = upgrade(json.loads(raw)) if raw is not None else {}
        try:
            more = json.loads(later) if later else {}
        except ValueError as e:
            log.warning("newer settings unreadable, defaults used for them: %s", e)
            more = {}
        for part, keys in LATER.items():
            has, own = more.get(part) if isinstance(more, dict) else None, doc.setdefault(part, {})
            if isinstance(has, dict) and isinstance(own, dict):
                doc[part] = {**{k: has[k] for k in keys if k in has}, **own}
        return _readable(doc)
    except (ValueError, TypeError, AttributeError, ValidationError) as e:  # never block the app on a bad settings document
        log.warning("settings unreadable, defaults used: %s", e)
        return AppSettings()


def load(db: Session) -> AppSettings:
    row, later = db.get(AppSetting, KEY), db.get(AppSetting, LATER_KEY)
    return parse(row.value if row else None, later.value if later else None)


def split(s: AppSettings) -> tuple[dict[str, Any], dict[str, Any]]:
    """What every build since B5 reads, and what came after it."""
    doc = s.dump()
    return doc, {part: {k: doc[part].pop(k) for k in keys} for part, keys in LATER.items()}


def store(db: Session, s: AppSettings) -> None:
    for key, doc in zip((KEY, LATER_KEY), split(s)):
        raw = json.dumps(doc, ensure_ascii=False)
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=raw))
        else:
            row.value = raw


def settle(db: Session) -> bool:
    """At the start: a document of B5.1 has its newer field among the old ones. It is laid out as above at once, not with the
    first change, so that an earlier build may be opened on this data at any time."""
    row = db.get(AppSetting, KEY)
    try:
        doc = json.loads(row.value) if row else {}
        mixed = any(k in doc.get(part, {}) for part, keys in LATER.items() for k in keys)
        upgrade(doc)
    except (ValueError, TypeError, AttributeError):
        return False
    if mixed:
        store(db, load(db))
    return mixed
