"""app.domain.dice (server RNG helpers kept for create_app(rng=...) and tests), ported from the M1 features."""

from collections import Counter

import pytest
from pydantic import ValidationError

from app.domain.dice import SIDES, RollRequest, roll_values, seeded_rng


@pytest.mark.parametrize("sides", SIDES)
def test_every_die_stays_in_range_and_hits_both_ends(sides):
    rng = seeded_rng(sides)
    vals = Counter()
    for _ in range(4000 if sides == 100 else 1000):
        vals.update(roll_values(RollRequest(sides=sides, count=1), rng))
    assert min(vals) == 1 and max(vals) == sides and set(vals) <= set(range(1, sides + 1))


def test_modifier_and_multiple_dice():
    vals = roll_values(RollRequest(sides=8, count=5, modifier=-3), seeded_rng(3))
    assert len(vals) == 5 and all(1 <= v <= 8 for v in vals)


@pytest.mark.parametrize("bad", [
    {"sides": 7}, {"sides": 20, "count": 0}, {"sides": 20, "count": 21}, {"sides": 20, "modifier": 101},
    {"sides": "20; drop"},
])
def test_invalid_rolls_rejected(bad):
    with pytest.raises(ValidationError):
        RollRequest.model_validate(bad)
