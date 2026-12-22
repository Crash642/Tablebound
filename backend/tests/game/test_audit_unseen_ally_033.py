"""0.3.3 audit A20: an enemy the party sees helps an ally that stands in the fog and has never been seen. The players are
told of the deed, not of the ally: neither its id nor its name (the healing itself was already kept from them)."""

from __future__ import annotations

import json

import pytest

from app.game.engine import log_visible

from .factory import enemy, make_version
from .test_r2_fixes import hero, ok, start_game

MEND = {"id": "ab.mend", "kind": "ability", "name": "Mend", "target": "ally", "range": 8,
        "ops": [{"op": "heal", "amount": 2, "target": "ally"}]}


def healed(ally_cell: dict):
    v = make_version([{"id": "h", "ref": "en.healer", "cell": {"x": 4, "y": 2}},
                      {"id": "w", "ref": "en.goblin", "cell": ally_cell}],
                     extra_defs=[MEND, enemy("en.healer", "support", {"support": 1}, attacks=[], abilities=["ab.mend"])])
    pt, ctx = start_game(v, [hero("ann")])
    pt = pt.model_copy(deep=True)
    pt.characters["s1.w"].hp = 1
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.characters["s1.w"].hp == 3
    return out.logs


@pytest.mark.parametrize("who", ["hero:ann", "public"])
def test_an_unseen_ally_is_not_named_to_the_players(who):
    told = [e for e in healed({"x": 9, "y": 5}) if log_visible(e.audience, who)]
    assert [e.data["ability_name"] for e in told if e.kind == "ability"] == ["Mend"]
    assert not [e for e in told if "s1.w" in json.dumps(e.data)]


def test_an_ally_in_sight_is_named_as_before():
    told = [e for e in healed({"x": 4, "y": 3}) if log_visible(e.audience, "public")]
    assert [e.data["target"] for e in told if e.kind == "ability"] == ["s1.w"]
