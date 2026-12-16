"""Rules-v2 RNG (ADR-0012 §3, ADR-0007 idea): the server is the only source of digital dice.

The engine never keeps a live RNG object between commands. A playthrough stores
``rng_seed`` and ``rng_cursor``; every draw is a pure function of (seed, cursor) and
advances the cursor. Replaying the same commands from the same state therefore
produces exactly the same rolls, and a stored state can be resumed without any
hidden generator state.

``CounterRng`` is the production source (SHA-256 counter mode, unbiased by
rejection sampling). ``ScriptedRng`` is for tests that need specific faces.
The seed is secret: views never expose it (a player could predict rolls).
"""

from __future__ import annotations

import hashlib
import secrets
from typing import Protocol


class RngSource(Protocol):
    def draw(self, seed: int, cursor: int, lo: int, hi: int) -> int:
        """Return an integer in [lo, hi] determined by (seed, cursor)."""
        ...


class CounterRng:
    """Deterministic counter-mode generator: value = H(seed, cursor, attempt)."""

    def draw(self, seed: int, cursor: int, lo: int, hi: int) -> int:
        if hi < lo:
            raise ValueError("empty range")
        span = hi - lo + 1
        limit = (1 << 64) - ((1 << 64) % span)
        attempt = 0
        while True:
            h = hashlib.sha256(f"{seed}:{cursor}:{attempt}".encode()).digest()
            v = int.from_bytes(h[:8], "big")
            if v < limit:
                return lo + v % span
            attempt += 1


class ScriptedRng:
    """Test helper: returns queued values (clamped into range check), then falls back to CounterRng."""

    def __init__(self, values: list[int] | None = None):
        self.values = list(values or [])
        self._fallback = CounterRng()

    def push(self, *values: int) -> None:
        self.values.extend(values)

    def draw(self, seed: int, cursor: int, lo: int, hi: int) -> int:
        if self.values:
            v = self.values.pop(0)
            if not lo <= v <= hi:
                raise ValueError(f"scripted value {v} outside {lo}..{hi}")
            return v
        return self._fallback.draw(seed, cursor, lo, hi)


DEFAULT_RNG = CounterRng()


def new_seed() -> int:
    """A fresh secret seed for a live playthrough (tests pass an explicit seed instead)."""
    return secrets.randbits(62)
