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
    from app.adventure import rules
    out = {"revision": s.revision, "campaign": s.name,
           "table": public_view(s).model_dump(mode="json"), "adventure": adventure_view(s)}
    if s.rules is not None:  # E4 only: old campaigns keep the exact old view
        out["rules"] = {"id": s.rules.id, "version": s.rules.version, "checks": s.rules.checks,
                        "actions": s.rules.actions, "with_gm": s.rules.with_gm}
        out["pending_roll"] = rules.pending_public(s)
        out["requests"] = [r.model_dump(mode="json", exclude={"by_device", "action"}) for r in s.requests]
        if s.pending_roll is not None and out["adventure"]:
            out["adventure"]["choices"] = []  # nothing else happens until the dice are in
    return out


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
    if s.rules is not None:  # E4: own requests, and the waiting roll when it is this hero's
        from app.adventure import rules
        out["rules"] = {"id": s.rules.id, "version": s.rules.version, "checks": s.rules.checks,
                        "actions": s.rules.actions, "with_gm": s.rules.with_gm}
        pr = rules.pending_public(s)
        out["pending_roll"] = pr if pr and pr["hero_id"] == hero_id else None
        out["roll_waiting"] = pr is not None
        out["requests"] = rules.mine(s, hero_id)
        if pr is not None:
            out["adventure"]["choices"] = []
    return out
