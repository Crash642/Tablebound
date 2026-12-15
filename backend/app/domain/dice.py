"""Dice: the server is the only source of truth. Animations only replay these values."""

from __future__ import annotations

import random
import secrets
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

SIDES = (4, 6, 8, 10, 12, 20, 100)
MAX_COUNT = 20
MAX_MOD = 100


class Rng(Protocol):
    def randint(self, a: int, b: int) -> int: ...


def system_rng() -> Rng:
    return secrets.SystemRandom()


def seeded_rng(seed: int) -> Rng:
    """Deterministic RNG for tests only."""
    return random.Random(seed)


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RollRequest(_P):
    sides: int
    count: int = Field(1, ge=1, le=MAX_COUNT)
    modifier: int = Field(0, ge=-MAX_MOD, le=MAX_MOD)
    visibility: Literal["public", "secret"] = "public"
    label: str = Field("", max_length=60)

    @model_validator(mode="after")
    def _sides(self):
        if self.sides not in SIDES:
            raise ValueError(f"sides must be one of {SIDES}")
        return self


class ManualRoll(RollRequest):
    """Result of physical dice typed in by the GM: validated, never re-rolled."""

    values: list[int] = Field(min_length=1, max_length=MAX_COUNT)

    @model_validator(mode="after")
    def _values(self):
        if len(self.values) != self.count:
            raise ValueError("values must have exactly `count` entries")
        if any(not 1 <= v <= self.sides for v in self.values):
            raise ValueError(f"each value must be within 1..{self.sides}")
        return self


class RollResult(_P):
    id: str
    sides: int
    count: int
    modifier: int
    values: list[int]
    total: int
    source: Literal["digital", "manual"]
    visibility: Literal["public", "secret"]
    label: str
    initiator: str
    created_at: str

    def notation(self) -> str:
        mod = f"{self.modifier:+d}" if self.modifier else ""
        return f"{self.count}d{self.sides}{mod}"


def roll_values(req: RollRequest, rng: Rng) -> list[int]:
    return [rng.randint(1, req.sides) for _ in range(req.count)]
