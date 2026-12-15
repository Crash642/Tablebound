"""Player view (role `player`, ADR-0008): the public table plus the current adventure node.

Contains no other nodes, no goto targets and no flags: what is not on screen yet cannot leak.
"""

from __future__ import annotations

from typing import Any

from app.adventure import engine
from app.adventure.scenario import ScenarioError, load_scenario
from app.domain.state import SessionState, public_view


def adventure_view(s: SessionState) -> dict[str, Any] | None:
    if s.adventure is None:
        return None
    try:
        scn = load_scenario(s.adventure.scenario_id)
    except ScenarioError:
        return None
    return engine.view(scn, s.adventure, s.revision).model_dump(mode="json")


def player_view(s: SessionState) -> dict[str, Any]:
    return {"revision": s.revision, "campaign": s.name,
            "table": public_view(s).model_dump(mode="json"), "adventure": adventure_view(s)}
