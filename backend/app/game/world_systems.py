"""WORLD systems entry point: one installer for the engine hooks + role view fragments.

Usage::

    from app.game.world_systems import install_all, world_view_fragments
    ctx = build_context(version, actor, installers=[install_all])
    view = public_view(pt, ctx, logs); view["world"] = world_view_fragments(pt, "public")
    hero = hero_view(pt, ctx, "ann", logs); hero["world"] = world_view_fragments(pt, "hero", "ann")
    gm = gm_view(pt, ctx, logs); gm["world"] = world_view_fragments(pt, "gm")

Install order matters only for listeners on the same engine event and is fixed here:
quests (initial activation before anything reacts to the first scene entry) -> triggers -> narrative
(narration sees the state the triggers produced) -> events -> dialogue -> challenges.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from app.game import challenges, dialogue, events, narrative, party, quests, sparring, triggers
from app.game.state import Playthrough

if TYPE_CHECKING:
    from app.game.engine import Hooks

MODULES = (quests, triggers, narrative, events, dialogue, party, sparring, challenges)


def install_all(hooks: "Hooks") -> None:
    for m in MODULES:
        m.install(hooks)


def world_view_fragments(state: Playthrough, role: Literal["public", "hero", "gm"],
                         hero_id: str | None = None, mine: list[str] | None = None) -> dict[str, Any]:
    """JSON-ready WORLD additions for a role view. Never contains secret motives of other heroes,
    unrevealed pool events / order, future narrative points or another hero's private dialogue.
    ``mine``: all the heroes this screen speaks for (default: ``hero_id`` alone)."""
    if role == "hero" and hero_id not in state.heroes:
        raise KeyError("unknown hero")
    gm = role == "gm"
    out: dict[str, Any] = {"narrative": None, "dialogue": None, "challenges": []}

    p = state.pause
    if p is not None and p.kind == "narrative":
        out["narrative"] = {"point": p.id, "text_id": p.data.get("text_id"), "text": p.data.get("text", ""),
                            "audio": p.data.get("audio"), "awaiting": list(p.awaiting)}

    s = (state.world.get("dialogue") or {}).get("active")
    if s is not None:
        own = role == "hero" and hero_id == s["hero"]
        if not s["private"] or own or gm:
            r = s.get("render") or {}
            opts = [o for o in r.get("options", [])
                    if not o.get("secret") or gm or (own and o.get("secret_for") == hero_id)]
            if not gm and state.campaign_id == "witches_spoon":       # the script's own names tell the right answer
                opts = [{**o, "id": dialogue.option_alias(r["options"], o["id"])} for o in opts]
            if not gm:
                opts = [{k: v for k, v in o.items() if k != "secret_for"} for o in opts]
            out["dialogue"] = {"session": s["id"], "step": s["step"], "npc": s["npc"], "hero": s["hero"],
                               "private": s["private"], "awaiting_check": s["awaiting_check"],
                               "speaker": r.get("speaker"), "text": r.get("text"),
                               # U10: the line's voice-over; a private talk never reaches a shared screen at all
                               **({"audio": r["audio"]} if r.get("audio") else {}),
                               **({"later": True} if r.get("later") else {}),
                               **({"own": True} if r.get("own") else {}),      # only who plays this hero answers it
                               # what only the speaking hero understands: its own phone, never the shared table
                               **({"aside": r["aside"]} if r.get("aside") and (own or gm or state.mode == "solo") else {}),
                               "options": [dict(o) for o in opts]}
            if "party" in s:                 # asked of everybody: each screen gets the lists of its own heroes only
                seats = (mine or [hero_id]) if role == "hero" else [h for h in state.heroes if state.characters[h].controller == "pc"
                                                                    or (gm and state.mode == "test")]
                q = party.shown(s, seats, alias=not gm and state.campaign_id == "witches_spoon", own=role == "hero")   # type: ignore[arg-type]
                out["dialogue"].update(party=q, options=[dict(o) for o in q["seats"][0]["options"]] if q["seats"] else [])
            if s.get("forced"):
                out["dialogue"]["forced"] = True
        else:   # another hero's private conversation: only the fact that it is going on (blocks the table)
            out["dialogue_busy"] = {"hero": s["hero"], "npc": s["npc"], "private": True}

    for c in (state.world.get("challenges") or {}).get("items", {}).values():
        if gm:
            out["challenges"].append({k: (dict(v) if isinstance(v, dict) else (list(v) if isinstance(v, list) else v))
                                      for k, v in c.items()})
        elif role == "hero" and hero_id in (c["performer"], *c["judges"]) or (
                role == "hero" and c["self_confirm"] and hero_id == c["performer"]):
            out["challenges"].append({"id": c["id"], "instruction": c["instruction"], "status": c["status"],
                                      "performer": c["performer"],
                                      "role": "performer" if hero_id == c["performer"] else "judge",
                                      "can_vote": c["status"] == "open" and (
                                          hero_id in c["judges"] or (c["self_confirm"] and hero_id == c["performer"]))
                                      and hero_id not in c["votes"]})

    if sparring.state(state) is not None:            # a training fight: who is in the ring, everybody sees it
        out["spar"] = sparring.view(state)

    if gm:
        pools = (state.events or {}).get("pools", {})
        out["event_pools"] = {k: {"order": list(v["order"]), "cursor": v["cursor"], "cycle": v["cycle"],
                                  "used": list(v["used"]), "exhausted": v["exhausted"], "checks": v["checks"]}
                              for k, v in sorted(pools.items())}
        out["triggers_fired"] = dict((state.world.get("triggers") or {}).get("fired", {}))
        out["narrative_fired"] = dict((state.world.get("narrative") or {}).get("fired", {}))
    return out
