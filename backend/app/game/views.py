"""Role views of a playthrough (master task §2.2). Pure functions returning JSON-ready dicts.

* ``gm_view``      — the whole live state for the GM (or the trusted editor test), minus the RNG seed.
* ``public_view``  — what the projector / shared table may show: no author-hidden or unexplored
                     enemies/objects, no inventories, no secret quests, no private or GM logs,
                     no pause payloads, no RNG data.
* ``hero_view``    — ``public_view`` + the hero's own private block (inventory, effective stats,
                     own pending check, own secret quests, own private logs) and the legal move
                     cells for that hero only while it is their turn. Never other heroes' secrets.

Shapes (stable keys; a later privacy test can diff them):
  public_view -> {format, id, mode, dice_mode, death_mode, started, outcome, combat,
                  enemy_control, round, turn{side, active, movement_left}, pause{kind,id,awaiting}|None,
                  pending{check, hero, kind, stat, target, dice}|None, scene{id,name,grid,explored,atmosphere}|None,
                  heroes[...], enemies[...], npcs[...], objects[...], quests[...], logs[...]}
  hero_view   -> public_view + {viewer: hero_id, me{...}, legal_moves[[x,y]...], my_pending|None}
  gm_view     -> public_view-like keys with everything visible + {hidden flags, state (full dump without rng_seed)}
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterable

from app.game import effects as fx
from app.game.state import Character, LogEntry, ObjectState, Playthrough

if TYPE_CHECKING:
    from app.game.engine import EngineContext


def visible_logs(logs: Iterable[LogEntry], viewer: str) -> list[dict[str, Any]]:
    """viewer: 'public' | 'gm' | 'hero:<id>'."""
    out = []
    for e in logs:
        if e.audience == "all" or viewer == "gm" or e.audience == viewer:
            out.append(e.model_dump(mode="json"))
    return out


def _explored(pt: Playthrough, scene: str | None, x: int | None, y: int | None) -> bool:
    if scene is None or x is None or y is None:
        return True
    ss = pt.scenes.get(scene)
    if ss is None or not ss.explored:
        return True
    return ss.explored[y][x] == "1"


def _char_visible(pt: Playthrough, ch: Character) -> bool:
    if ch.pos.scene != pt.scene:
        return False
    if ch.side == "hero":
        return True
    return not ch.hidden and _explored(pt, ch.pos.scene, ch.pos.x, ch.pos.y)


def _obj_visible(pt: Playthrough, o: ObjectState) -> bool:
    return not o.hidden and not o.removed and _explored(pt, pt.scene, o.x, o.y)


def _statuses(ch: Character) -> list[dict[str, Any]]:
    out = []
    if ch.temp_buff is not None:
        b = ch.temp_buff
        out.append({"canonical": b.canonical, "effect": b.ref, "polarity": b.polarity, "remaining": b.remaining,
                    "control": b.control})
    for canon, s in sorted(ch.debuffs.items()):
        out.append({"canonical": canon, "effect": s.ref, "polarity": s.polarity, "remaining": s.remaining,
                    "control": s.control})
    return out


def _char_public(ch: Character) -> dict[str, Any]:
    return {"id": ch.id, "side": ch.side, "name": ch.name, "ref": ch.ref, "class_id": ch.class_id,
            "hp": ch.hp, "max_hp": ch.max_hp, "alive": ch.alive,
            "pos": {"scene": ch.pos.scene, "x": ch.pos.x, "y": ch.pos.y},
            "statuses": _statuses(ch),
            **({"equipped": dict(ch.equipped), "revive_left": ch.revive_left} if ch.side == "hero" else {})}


def _obj_public(ctx: "EngineContext", o: ObjectState) -> dict[str, Any]:
    d = ctx.catalog.defs.get(o.ref)
    out: dict[str, Any] = {"id": o.id, "ref": o.ref, "name": d.name if d else o.ref, "kind": o.kind,
                           "subtype": getattr(d, "subtype", None), "x": o.x, "y": o.y, "state": o.state,
                           "looted": o.looted}
    states = getattr(d, "states", [])
    if o.kind == "world_object" and ("open" not in states or o.state == "open") and getattr(d, "subtype", "") == "container":
        out["contents"] = list(o.contents)
    return out


def _quest_visible(q: dict[str, Any], viewer: str) -> bool:
    if viewer == "gm":
        return True
    if not q.get("secret"):
        return True
    return viewer.startswith("hero:") and q.get("hero") == viewer[5:]


def public_view(pt: Playthrough, ctx: "EngineContext", logs: Iterable[LogEntry] = (), _viewer: str = "public") -> dict[str, Any]:
    gm = _viewer == "gm"
    scene = None
    if pt.scene is not None:
        sd = ctx.scene_def(pt.scene)
        m = ctx.map_for(sd)
        ss = pt.scenes[pt.scene]
        scene = {"id": sd.id, "name": sd.name, "map": m.id, "image": m.image,
                 "grid": m.grid.model_dump(mode="json") if m.grid else None,
                 "explored": list(ss.explored), "atmosphere": ss.atmosphere}
    chars = [c for c in pt.characters.values() if c.pos.scene == pt.scene and (gm or _char_visible(pt, c))]
    active = pt.turn.active
    if active and not gm and active in pt.characters and not _char_visible(pt, pt.characters[active]):
        active = "hidden"
    pending = None
    if pt.pending is not None:
        p = pt.pending
        pending = {"check": p.id, "hero": p.hero, "kind": p.kind, "stat": p.stat, "target": p.target,
                   "modifier": p.modifier, "dice": f"{p.dice_count}d{p.dice_sides}"}
    objects = []
    if pt.scene is not None:
        for o in pt.scenes[pt.scene].objects.values():
            if gm or _obj_visible(pt, o):
                po = _obj_public(ctx, o)
                if gm:
                    po.update(hidden=o.hidden, removed=o.removed, contents=list(o.contents), open_group=o.open_group)
                objects.append(po)
    view: dict[str, Any] = {
        "format": pt.format, "id": pt.id, "mode": pt.mode, "dice_mode": pt.dice_mode, "death_mode": pt.death_mode,
        "started": pt.started, "outcome": pt.outcome, "combat": pt.combat,
        "enemy_control": pt.enemy_control.mode, "round": pt.turn.round,
        "turn": {"side": pt.turn.side, "active": active,
                 "movement_left": pt.turn.movement_left if active != "hidden" else None},
        "pause": {"kind": pt.pause.kind, "id": pt.pause.id, "awaiting": list(pt.pause.awaiting)} if pt.pause else None,
        "pending": pending,
        "scene": scene,
        "heroes": [_char_public(pt.characters[h]) for h in pt.heroes],
        "enemies": [_char_public(c) for c in chars if c.side == "enemy"],
        "npcs": [_char_public(c) for c in chars if c.side == "npc"],
        "objects": objects,
        "quests": [{"id": k, **{kk: vv for kk, vv in v.items() if kk not in ("hero",) or gm}}
                   for k, v in sorted(pt.quests.items()) if _quest_visible(v, _viewer)],
        "logs": visible_logs(logs, _viewer if _viewer != "public" else "public"),
    }
    return view


def hero_view(pt: Playthrough, ctx: "EngineContext", hero_id: str, logs: Iterable[LogEntry] = ()) -> dict[str, Any]:
    from app.game.engine import legal_moves
    if hero_id not in pt.heroes:
        raise KeyError("unknown hero")
    view = public_view(pt, ctx, logs, _viewer=f"hero:{hero_id}")
    ch = pt.characters[hero_id]
    view["viewer"] = hero_id
    view["me"] = {
        **_char_public(ch),
        "inventory": list(ch.inventory),
        "abilities": list(ch.abilities),
        "cooldowns": dict(ch.cooldowns),
        "permanent_effects": list(ch.permanent_effects),
        "base_stats": dict(ch.base_stats),
        "effective_stats": fx.effective_stats(ctx, ch),
        "defense": fx.defense(ctx, ch),
        "movement": fx.movement(ctx, ch),
        "control_immunity": ch.control_immunity,
        "controller": ch.controller,
    }
    view["legal_moves"] = [list(c) for c in legal_moves(pt, ctx, hero_id)]
    p = pt.pending
    view["my_pending"] = ({"check": p.id, "kind": p.kind, "stat": p.stat, "target": p.target, "modifier": p.modifier,
                           "dice_count": p.dice_count, "dice_sides": p.dice_sides}
                          if p is not None and p.hero == hero_id else None)
    return view


def gm_view(pt: Playthrough, ctx: "EngineContext", logs: Iterable[LogEntry] = ()) -> dict[str, Any]:
    view = public_view(pt, ctx, logs, _viewer="gm")
    for e in view["enemies"] + view["npcs"]:
        ch = pt.characters[e["id"]]
        e.update(hidden=ch.hidden, engaged=ch.engaged, effective_stats=fx.effective_stats(ctx, ch),
                 defense=fx.defense(ctx, ch))
    view["pause"] = pt.pause.model_dump(mode="json") if pt.pause else None
    view["enemy_control_requested"] = pt.enemy_control.requested
    view["state"] = pt.model_dump(mode="json", exclude={"rng_seed"})
    return view
