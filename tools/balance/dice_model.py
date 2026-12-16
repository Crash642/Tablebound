"""Exact outcome models of candidate dice families (model-only).

A check is ``roll + modifier >= target`` for sum families, or ``successes >= target`` for the
d6 pool (pool size = POOL_BASE + modifier, at least 1). Optional "natural" rule: the extreme
natural results always fail / always succeed, so no offered check is ever 0% or 100%
(product rule: an unblockable attack still may miss).
"""

from __future__ import annotations

from fractions import Fraction
from functools import lru_cache
from itertools import product
from math import comb

LEVELS = ["trivial", "easy", "normal", "hard", "very_hard", "heroic"]
MODS = list(range(-2, 9))


@lru_cache(maxsize=None)
def sum_dist(count: int, sides: int) -> dict[int, Fraction]:
    """Exact distribution of the sum of ``count`` d``sides``."""
    dist: dict[int, int] = {}
    for faces in product(range(1, sides + 1), repeat=count):
        s = sum(faces)
        dist[s] = dist.get(s, 0) + 1
    total = sides ** count
    return {k: Fraction(v, total) for k, v in sorted(dist.items())}


class SumFamily:
    def __init__(self, fid: str, count: int, sides: int, nat_fail_max: int, nat_succ_min: int,
                 common_physical: bool):
        self.id = fid
        self.count = count
        self.sides = sides
        self.nat_fail_max = nat_fail_max  # natural sum <= this always fails (if naturals on)
        self.nat_succ_min = nat_succ_min  # natural sum >= this always succeeds
        self.common_physical = common_physical
        self.dist = sum_dist(count, sides)

    def p_success(self, modifier: int, target: int, naturals=True) -> Fraction:
        """naturals: True = both extremes, "fumble" = only the low extreme fails, False = none."""
        p = Fraction(0)
        for s, ps in self.dist.items():
            if naturals and s <= self.nat_fail_max:
                continue
            if (naturals is True and s >= self.nat_succ_min) or s + modifier >= target:
                p += ps
        return p

    def dice_entered(self, modifier: int) -> int:
        return self.count

    def describe(self) -> str:
        return f"{self.count}d{self.sides} + modifier >= target"


class PoolFamily:
    """d6 pool: roll POOL_BASE+modifier dice, each die >= face_min is a success."""

    def __init__(self, fid: str = "d6pool", base: int = 3, face_min: int = 4):
        self.id = fid
        self.base = base
        self.face_min = face_min
        self.p_die = Fraction(7 - face_min, 6)
        self.common_physical = True

    def pool(self, modifier: int) -> int:
        return max(1, self.base + modifier)

    def p_success(self, modifier: int, target: int, naturals: bool = True) -> Fraction:
        n = self.pool(modifier)
        p = self.p_die
        if target <= 0:
            return Fraction(1)
        return sum((comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(target, n + 1)),
                   Fraction(0))

    def dice_entered(self, modifier: int) -> int:
        return self.pool(modifier)

    def describe(self) -> str:
        return f"pool of {self.base}+modifier d6, success on {self.face_min}+, count successes >= target"


FAMILIES = {
    "2d6": SumFamily("2d6", 2, 6, nat_fail_max=2, nat_succ_min=12, common_physical=True),
    "3d6": SumFamily("3d6", 3, 6, nat_fail_max=4, nat_succ_min=17, common_physical=True),
    "d20": SumFamily("d20", 1, 20, nat_fail_max=1, nat_succ_min=20, common_physical=False),
    "d6pool": PoolFamily(),
}

# Readable difficulty scales (targets). Pool targets are successes needed.
DEFAULT_SCALES = {
    "2d6": {"trivial": 5, "easy": 7, "normal": 9, "hard": 11, "very_hard": 13, "heroic": 15},
    "3d6": {"trivial": 8, "easy": 10, "normal": 13, "hard": 15, "very_hard": 17, "heroic": 20},
    "d20": {"trivial": 6, "easy": 9, "normal": 13, "hard": 16, "very_hard": 19, "heroic": 23},
    "d6pool": {"trivial": 1, "easy": 2, "normal": 3, "hard": 4, "very_hard": 5, "heroic": 6},
}

# Candidate-1 check: 2d6 + modifier >= target, double-1 always fails (engine fumble
# "min_roll_fail"); double-6 on a success is a crit (+2 damage, "natural_max_plus2") but does NOT
# auto-succeed (engine semantics), so very high targets stay honestly out of reach.
CANDIDATE_FAMILY = "2d6"
CANDIDATE_NATURALS = "fumble"


def p_check(modifier: int, level_or_target, family: str = CANDIDATE_FAMILY,
            naturals="fumble") -> float:
    fam = FAMILIES[family]
    target = DEFAULT_SCALES[family][level_or_target] if isinstance(level_or_target, str) \
        else level_or_target
    return float(fam.p_success(modifier, target, naturals))


def roll_check(rng, modifier: int, target: int, naturals="fumble") -> tuple[bool, bool, int]:
    """Candidate-1 check simulated with an explicit RNG (2d6). Returns (success, crit, sum)."""
    a, b = rng.randint(1, 6), rng.randint(1, 6)
    s = a + b
    if naturals and s == 2:
        return False, False, s
    if naturals is True and s == 12:
        return True, True, s
    ok = s + modifier >= target
    return ok, ok and s == 12, s
