"""Independent audit (Codex, adc84fe) F12: map id uniqueness does not depend on the grid (failed before the fix)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.game.world import MapDef

# ============================================================================ F12


def test_f12_duplicate_ids_are_refused_without_a_grid_too():
    base = {"id": "map.nogrid", "name": "No grid"}
    MapDef.model_validate({**base, "points": [{"id": "in", "kind": "entry"}, {"id": "out", "kind": "exit"}]})
    with pytest.raises(ValidationError, match="duplicate local ids"):
        MapDef.model_validate({**base, "points": [{"id": "in", "kind": "entry"}, {"id": "in", "kind": "exit"}]})
    with pytest.raises(ValidationError, match="duplicate local ids"):
        MapDef.model_validate({**base, "points": [{"id": "a", "kind": "entry"}],
                               "objects": [{"id": "a", "ref": "obj.chest"}]})
    with pytest.raises(ValidationError, match="duplicate story point ids"):
        MapDef.model_validate({**base, "story_points": [{"id": "s"}, {"id": "s"}]})
