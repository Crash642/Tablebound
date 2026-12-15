"""Adventure progress stored inside SessionState (ADR-0008) and the player view DTO.

Kept free of app.domain.state imports so that state.py can embed AdventureState.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Stat = Literal["sila", "lovk", "razum"]
STAT_NAMES: dict[str, str] = {"sila": "Сила", "lovk": "Ловкость", "razum": "Разум"}
LOG_MAX = 80


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class HeroState(_S):
    hp: int = Field(ge=0, le=99)
    items: list[str] = Field(default_factory=list, max_length=30)


class CheckRoll(_S):
    roll_id: str
    hero: str
    stat: Stat
    values: list[int]
    bonus: int
    total: int
    dc: int
    success: bool


class LogEntry(_S):
    n: int
    kind: Literal["story", "action", "check", "effect", "system"]
    text: str = Field(max_length=2000)
    hero: str | None = None
    roll: CheckRoll | None = None


class AdventureState(_S):
    scenario_id: str
    mode: Literal["turns", "free"] = "turns"
    node_id: str
    heroes: dict[str, HeroState]
    active: str
    flags: dict[str, bool | int | str] = Field(default_factory=dict)
    used: list[str] = Field(default_factory=list)  # "node/choice" of spent one-time choices
    visited: list[str] = Field(default_factory=list)
    checkpoint: str
    status: Literal["playing", "defeated", "ended"] = "playing"
    ending: str | None = None  # node id of the reached ending
    defeats: int = 0
    seq: int = 0
    log: list[LogEntry] = Field(default_factory=list)


# --- player view: only what the players may see now ---------------------------------------

class ViewCheck(_S):
    stat: Stat
    stat_name: str
    dc: int


class ViewChoice(_S):
    id: str
    label: str
    kind: str
    check: ViewCheck | None = None


class ViewItem(_S):
    id: str
    name: str
    desc: str
    kind: str
    usable: bool


class ViewHero(_S):
    id: str
    name: str
    title: str
    stats: dict[str, int]
    hp: int
    max_hp: int
    down: bool
    items: list[ViewItem]


class ViewEnding(_S):
    title: str
    text: str
    kind: str


class AdventureView(_S):
    revision: int
    scenario_title: str
    mode: str
    status: str
    node_id: str  # the current node only (stale-click guard); never any other node
    node_title: str
    node_text: str
    choices: list[ViewChoice]
    heroes: list[ViewHero]
    active: str
    log: list[LogEntry]
    ending: ViewEnding | None = None
    defeats: int
