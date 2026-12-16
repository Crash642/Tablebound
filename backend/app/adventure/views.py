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


def hero_view(s: SessionState, hero_id: str) -> dict[str, Any]:
    """Follow-up E3: what ONE hero's phone gets. Its own hero in full (stats, HP, inventory), the
    team only as name/HP/down (no other inventory), the current node and the choices — `my_turn`
    says whether this hero may act now (turns mode). No map, no fog, no other node, no flags."""
    adv = adventure_view(s)
    out: dict[str, Any] = {"revision": s.revision, "campaign": s.name, "paused": s.paused, "hero_id": hero_id,
                           "adventure": None}
    if adv is None:
        return out
    me = next((h for h in adv["heroes"] if h["id"] == hero_id), None)
    team = [{"id": h["id"], "name": h["name"], "title": h["title"], "hp": h["hp"], "max_hp": h["max_hp"],
             "down": h["down"]} for h in adv["heroes"] if h["id"] != hero_id]
    my_turn = adv["status"] == "playing" and (adv["mode"] == "free" or adv["active"] == hero_id) and bool(me) \
        and not me["down"] and not s.paused
    out["adventure"] = {
        "scenario_title": adv["scenario_title"], "mode": adv["mode"], "status": adv["status"],
        "node_id": adv["node_id"], "node_title": adv["node_title"], "node_text": adv["node_text"],
        "choices": adv["choices"] if my_turn else [], "my_turn": my_turn, "active": adv["active"],
        "me": me, "team": team, "log": adv["log"], "ending": adv["ending"], "defeats": adv["defeats"]}
    return out
