"""Versioned, parameterised ruleset (rules v2, ADR-0012).

Every number the engine uses for checks, derived values, statuses, events and
capacity comes from a `Ruleset` instance. Nothing here is a final balance
decision: the values ship as research candidates (``data/ruleset_candidate_*.json``)
and a published campaign / playthrough pins the ruleset id + version it used.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

STATS: tuple[str, ...] = ("strength", "dexterity", "intellect", "endurance", "perception", "luck")
Stat = Literal["strength", "dexterity", "intellect", "endurance", "perception", "luck"]
DIFFICULTIES: tuple[str, ...] = ("trivial", "easy", "normal", "hard", "very_hard", "heroic")
Difficulty = Literal["trivial", "easy", "normal", "hard", "very_hard", "heroic"]

DATA_DIR = Path(__file__).with_name("data")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class DiceSpec(Strict):
    """Hero checks: roll `count` dice of `sides`, add the modifier, succeed when total >= target."""
    family: Literal["2d6", "3d6", "d20"]
    count: int = Field(ge=1, le=4)
    sides: int = Field(ge=4, le=20)

    @model_validator(mode="after")
    def _consistent(self) -> "DiceSpec":
        expect = {"2d6": (2, 6), "3d6": (3, 6), "d20": (1, 20)}[self.family]
        if (self.count, self.sides) != expect:
            raise ValueError(f"dice family {self.family} must be {expect[0]}d{expect[1]}")
        return self


class Linear(Strict):
    """value = clamp(floor(base + sum(per[stat] * effective_stat)), min, max)."""
    base: float
    per: dict[Stat, float] = Field(default_factory=dict)
    min: int = -100
    max: int = 1000


class StatRules(Strict):
    base_min: int = Field(ge=-3, le=10)
    base_max: int = Field(ge=0, le=20)
    budget: int = Field(ge=0, le=60)              # sum of the six base values for a player hero
    class_mod_min: int = Field(ge=-5, le=0)
    class_mod_max: int = Field(ge=0, le=5)
    class_mod_sum: int = Field(ge=-3, le=3)       # a class reshapes, it does not add raw power
    effective_min: int = Field(ge=-5, le=10)
    effective_max: int = Field(ge=0, le=30)

    @property
    def floor(self) -> int:
        """§1.4 / D13: an effective stat is never negative, whatever an older ruleset file says."""
        return max(0, self.effective_min)


class DerivedRules(Strict):
    hp: Linear
    defense: Linear          # target number for attacks against this character
    movement: Linear         # cells per turn on a grid scene
    melee_damage_bonus: Linear
    spell_damage_bonus: Linear | None = None   # magic attacks; None = no stat bonus
    initiative_note: str = "fixed hero order, no initiative roll"


class CombatRules(Strict):
    unarmed_damage: int = Field(ge=0, le=10)
    min_damage_on_hit: int = Field(ge=0, le=5)
    crit: Literal["none", "max_roll_double", "natural_max_plus2"] = "none"
    fumble: Literal["none", "min_roll_fail"] = "none"
    adjacent: Literal["orthogonal", "chebyshev"] = "chebyshev"   # melee reach / interaction adjacency


class StatusRules(Strict):
    temp_buff_slots: Literal[1] = 1
    debuff_replace: Literal["potency_then_remaining", "total_harm"] = "potency_then_remaining"
    stun_exit_stat: Stat = "endurance"
    control_immunity_turns: int = Field(ge=0, le=5)   # after a control ends, a fresh control cannot land
    max_control_turns: int = Field(ge=1, le=10)       # hard cap of any single control effect
    periodic_tick: Literal["start_of_own_turn"] = "start_of_own_turn"


class EventRules(Strict):
    curve: Literal["exp", "power", "logistic"]
    reference_impact: float = Field(gt=0, le=10)      # the "central reference point" of the impact scale
    steepness: float = Field(gt=0, le=10)
    p_max: float = Field(gt=0, le=1)                  # stage-1 ceiling
    p_min: float = Field(ge=0, le=1)
    stage2_difficulty: Difficulty                     # digital occurrence check (system roll, no modifier)
    default_frequency: Literal["turn", "round"] = "round"
    exhausted_policy: Literal["reshuffle_repeatable"] = "reshuffle_repeatable"


class CapacityRules(Strict):
    cells_per_container: float = Field(gt=0)
    cells_per_enemy: float = Field(gt=0)
    cells_per_event_trigger: float = Field(gt=0)
    cells_per_reward: float = Field(gt=0)
    entry_reserve_radius: int = Field(ge=0, le=5)
    no_grid_manual_cap: int = Field(ge=0, le=50)
    # Sublinear scaling of large areas (capacity.py): with U = usable cells (accessible minus entry reserves
    # minus mandatory paths), effective area A = U if U <= area_knee else area_knee * (U / area_knee) ** area_exponent;
    # budget[c] = floor(A / cells_per_c). Exponent 1 = linear.
    area_knee: int = Field(default=300, ge=1, le=40000)
    area_exponent: float = Field(default=0.75, gt=0, le=1)


class DeathRules(Strict):
    default_mode: Literal["permadeath"] = "permadeath"
    revive_attempts_lenient: int = Field(ge=0, le=5)
    revive_difficulty: Difficulty = "hard"
    revive_hp: int = Field(ge=1, le=20)
    revive_stat: Stat = "intellect"                   # stat of the reviving hero for the revive check


class ExplorationRules(Strict):
    """Fog of war: cells within `sight_radius` (Chebyshev, no line of sight yet) of a hero become explored."""
    sight_radius: int = Field(default=4, ge=1, le=20)


class Ruleset(Strict):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.\-]{0,63}$")
    version: int = Field(ge=1)
    status: Literal["research_candidate", "approved"] = "research_candidate"
    dice: DiceSpec
    difficulty: dict[Difficulty, int]               # target numbers on the hero dice
    stats: StatRules
    derived: DerivedRules
    combat: CombatRules
    statuses: StatusRules
    events: EventRules
    capacity: CapacityRules
    death: DeathRules
    exploration: ExplorationRules = ExplorationRules()
    notes: str = ""

    @model_validator(mode="after")
    def _complete(self) -> "Ruleset":
        if set(self.difficulty) != set(DIFFICULTIES):
            raise ValueError("difficulty must define every level of the readable scale")
        vals = [self.difficulty[d] for d in DIFFICULTIES]
        if vals != sorted(vals):
            raise ValueError("difficulty targets must be monotonic")
        return self

    # -- evaluation helpers (pure) -------------------------------------------------
    def eval(self, f: Linear, stats: dict[str, int]) -> int:
        import math
        v = f.base + sum(k * stats.get(s, 0) for s, k in f.per.items())
        return max(f.min, min(f.max, math.floor(v)))

    def target(self, level: str) -> int:
        return self.difficulty[level]  # type: ignore[index]


# A built-in fallback so tests and a clean checkout always have a valid ruleset.
# Values are a placeholder candidate; data/ruleset_candidate_*.json supersedes them.
BUILTIN = Ruleset(
    id="builtin-fallback", version=1,
    dice=DiceSpec(family="2d6", count=2, sides=6),
    difficulty={"trivial": 5, "easy": 7, "normal": 9, "hard": 11, "very_hard": 13, "heroic": 15},
    stats=StatRules(base_min=0, base_max=4, budget=10, class_mod_min=-1, class_mod_max=2,
                    class_mod_sum=1, effective_min=-1, effective_max=6),
    derived=DerivedRules(
        hp=Linear(base=8, per={"endurance": 2}, min=4, max=40),
        defense=Linear(base=7, per={"dexterity": 0.5, "endurance": 0.5}, min=5, max=15),
        movement=Linear(base=3, per={"dexterity": 0.5}, min=2, max=7),
        melee_damage_bonus=Linear(base=0, per={"strength": 0.5}, min=0, max=4),
    ),
    combat=CombatRules(unarmed_damage=1, min_damage_on_hit=1),
    statuses=StatusRules(control_immunity_turns=1, max_control_turns=3),
    events=EventRules(curve="exp", reference_impact=2.0, steepness=0.8, p_max=0.6, p_min=0.02,
                      stage2_difficulty="normal"),
    capacity=CapacityRules(cells_per_container=40, cells_per_enemy=25, cells_per_event_trigger=60,
                           cells_per_reward=50, entry_reserve_radius=1, no_grid_manual_cap=6),
    death=DeathRules(revive_attempts_lenient=1, revive_hp=1),
)


@lru_cache(maxsize=16)
def load(ruleset_id: str = "candidate-1") -> Ruleset:
    """Load a shipped ruleset by id. A missing or damaged file is an explicit error (D39): it is never replaced by
    another set of numbers. ``builtin-fallback`` is only used when it is named explicitly (tests, drafts)."""
    if ruleset_id == BUILTIN.id:
        return BUILTIN
    for path in sorted(DATA_DIR.glob("ruleset_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("id") == ruleset_id:
            return Ruleset.model_validate(data)
    raise KeyError(f"unknown ruleset {ruleset_id} (no data/ruleset_*.json declares it)")


def ruleset_hash(rs: Ruleset) -> str:
    """sha256 of the canonical JSON of every number of the ruleset (D06: the identity is the content)."""
    import hashlib
    body = json.dumps(rs.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class RulesetIntegrityError(ValueError):
    pass


def from_snapshot(snapshot: dict, expected_hash: str | None) -> Ruleset:
    """The ruleset frozen into a campaign version; refuses a snapshot whose content does not match its hash."""
    rs = Ruleset.model_validate(snapshot)
    if expected_hash is not None and ruleset_hash(rs) != expected_hash:
        raise RulesetIntegrityError(f"ruleset snapshot {rs.id} v{rs.version} does not match its hash")
    return rs
