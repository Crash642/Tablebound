"""Playthrough state (rules v2, ADR-0012 level 4) + the engine's result types.

Everything the reducer needs between commands lives in ``Playthrough``; nothing is
kept in memory elsewhere. The model is strict (unknown fields rejected) and
versioned (``format: 2``). The command revision / idempotency log is handled by
the storage service, not here.

World-system placeholders (``quests``, ``events``, ``dialogue``, ``narrative``
under ``world``) are owned by the later WORLD modules; the core engine only
creates / carries them.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.game.rules import Stat

Mode = Literal["gm", "no_gm", "solo", "test"]
DiceMode = Literal["digital", "physical"]
DeathMode = Literal["permadeath", "lenient"]
Side = Literal["hero", "enemy", "npc"]
Slot = Literal["weapon", "armor", "shield", "accessory"]
SLOTS: tuple[str, ...] = ("weapon", "armor", "shield", "accessory")
Audience = str   # "all" | "gm" | "hero:<id>"


class S(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=False)


class Pos(S):
    scene: str
    x: int | None = None          # None on a no-grid scene
    y: int | None = None

    def cell(self) -> tuple[int, int] | None:
        return None if self.x is None or self.y is None else (self.x, self.y)


class StatusInst(S):
    """An active lasting effect on a character (temporary buff or debuff/neutral by canonical)."""
    ref: str                      # effect definition id
    canonical: str
    polarity: Literal["buff", "debuff", "neutral"]
    mode: Literal["modifier", "periodic", "control"]
    potency: int
    remaining: int                # own turns left; decremented at the end of the owner's turn
    control: Literal["none", "stun", "root", "silence"] = "none"
    source: str | None = None     # character id that applied it
    # C-ENG-04: an effect that lands during the owner's own turn too late to be used in it (periodic, a harm, anything
    # after the turn's check) starts counting with the next turn, so «3 turns» really gives 3 turns
    fresh: bool = False


class Character(S):
    id: str
    side: Side
    name: str
    ref: str                      # hero: class id; enemy/npc: definition id
    class_id: str | None = None
    template_id: str | None = None
    base_stats: dict[Stat, int]
    hp: int
    max_hp: int
    pos: Pos
    alive: bool = True
    inventory: list[str] = Field(default_factory=list)                 # definition ids (repeats = several)
    equipped: dict[Slot, str | None] = Field(default_factory=lambda: {s: None for s in SLOTS})  # type: ignore[misc]
    abilities: list[str] = Field(default_factory=list)
    cooldowns: dict[str, int] = Field(default_factory=dict)
    permanent_effects: list[str] = Field(default_factory=list)         # passive/gear properties: never the buff slot
    temp_buff: StatusInst | None = None
    debuffs: dict[str, StatusInst] = Field(default_factory=dict)       # canonical -> instance (debuff + neutral)
    control_immunity: int = 0
    revive_left: int = 0
    controller: str | None = None   # hero: lobby slot/device label; never changed by a disconnect
    # enemy / npc
    hidden: bool = False          # author-hidden until revealed (never shown to players)
    engaged: bool = False         # enemy has been seen -> takes part in combat
    placement: str | None = None  # placement / encounter id it was spawned from


class ObjectState(S):
    id: str
    ref: str
    kind: Literal["world_object", "loose"]   # loose = an item lying on a cell
    x: int | None = None
    y: int | None = None
    state: str = "default"
    contents: list[str] = Field(default_factory=list)
    looted: bool = False
    hidden: bool = False
    open_group: str | None = None
    removed: bool = False         # picked up / destroyed
    opened: bool = False          # a successful open/search made the contents reachable
    used_ops: list[int] = Field(default_factory=list)   # interaction indices whose ops were granted (once each)
    # D34: failed risky attempts "<interaction index>:<tool or ->" -> hero ids; cleared when the object's state changes
    attempts: dict[str, list[str]] = Field(default_factory=dict)


class SceneState(S):
    id: str
    entered: bool = False
    objects: dict[str, ObjectState] = Field(default_factory=dict)
    explored: list[str] = Field(default_factory=list)   # rows of '0'/'1' (grid scenes only)
    atmosphere: str | None = None


class Turn(S):
    round: int = 1
    side: Literal["heroes", "enemies"] = "heroes"
    active: str | None = None
    last: str | None = None       # whose turn closed last (the order continues after it)
    movement_left: int = 0
    acted: bool = False           # a meaningful check was made this turn (the turn is ending)


class PendingCheck(S):
    id: str
    hero: str
    kind: str                     # attack | interact | use_item | ability | stun_exit | revive | <WORLD kinds>
    stat: Stat
    target: int                   # number to reach (difficulty target or defense)
    modifier: int                 # effective stat + bonuses, already summed
    dice_count: int
    dice_sides: int
    context: dict[str, Any] = Field(default_factory=dict)


class EnemyControl(S):
    mode: Literal["auto", "manual"] = "auto"
    requested: Literal["auto", "manual"] | None = None   # applied at the next turn boundary


class Pause(S):
    kind: str                     # "transition" (core) | "narrative" | "dialogue" | ... (WORLD)
    id: str
    awaiting: list[str] = Field(default_factory=list)   # "gm" | hero ids
    data: dict[str, Any] = Field(default_factory=dict)


class Playthrough(S):
    format: Literal[2] = 2
    id: str
    campaign_id: str
    campaign_version: int
    ruleset_id: str
    ruleset_version: int
    ruleset_hash: str | None = None     # D06: content hash of the numbers the playthrough started with
    mode: Mode
    test: bool = False
    started: bool = False
    dice_mode: DiceMode = "digital"
    death_mode: DeathMode = "permadeath"
    heroes: list[str] = Field(default_factory=list)       # fixed lobby order
    enemy_order: list[str] = Field(default_factory=list)  # spawn order
    characters: dict[str, Character] = Field(default_factory=dict)
    scene: str | None = None
    scenes: dict[str, SceneState] = Field(default_factory=dict)
    turn: Turn = Field(default_factory=Turn)
    combat: bool = False
    pending: PendingCheck | None = None
    enemy_control: EnemyControl = Field(default_factory=EnemyControl)
    flags: dict[str, bool] = Field(default_factory=dict)
    quests: dict[str, dict[str, Any]] = Field(default_factory=dict)   # WORLD: quests.py
    events: dict[str, Any] = Field(default_factory=dict)              # WORLD: events.py cursors/counters
    world: dict[str, Any] = Field(default_factory=dict)               # WORLD: dialogue/narrative/triggers state
    pause: Pause | None = None
    outcome: Literal["victory", "defeat", "neutral"] | None = None
    rng_seed: int = 0
    rng_cursor: int = 0
    log_seq: int = 0
    check_seq: int = 0
    # D23: the adventure's chronicle — meaningful entries only, with round/scene, bounded (CHRONICLE_MAX in engine);
    # each {seq, kind, audience, data, round, scene}; shown through the same audience rule as the log
    chronicle: list[dict[str, Any]] = Field(default_factory=list)

    def hero_chars(self) -> list[Character]:
        return [self.characters[h] for h in self.heroes]

    def party_size(self) -> int:
        """Living heroes (at least 1): what an encounter is sized for. A hero who died for good does not bring a
        second guard into the fight of the one who survived."""
        return max(1, sum(1 for h in self.hero_chars() if h.alive))

    def enemies(self) -> list[Character]:
        return [self.characters[e] for e in self.enemy_order if e in self.characters]


# ------------------------------------------------------------------ engine result types

class LogEntry(S):
    seq: int
    kind: str
    audience: Audience = "all"
    data: dict[str, Any] = Field(default_factory=dict)


class Rejection(S):
    code: str
    message: str


class EngineReject(Exception):
    """Raised inside the reducer; ``apply`` turns it into a Rejection and discards the working copy."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message or code
