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

Batch-4 additions (all role-filtered):
  every view  -> world (app.game.world_systems.world_view_fragments for the role), names {ref: {name, icon}} for the
                 definitions the view itself references, exits[...] of the current scene (explored exit cells only;
                 target name only for scenes already entered; condition_met as a bare yes/no), pause.text for a
                 narrative pause, pause.to_scene_name for a transition pause only when that scene was entered before.
  hero_view   -> objects[i].actions = engine.interaction_options for the viewing hero (same legality code as
                 ``interact``), legal_moves_by_hero {hero: cells} for every hero the device controls (solo: all;
                 GM view: the heroes entered at the computer).
  gm_view     -> enemies[i].attacks [{index, name, stat, range, damage, accuracy}] for manual ``enemy_act``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterable

from app.game import effects as fx
from app.game import sparring
from app.game import visibility as vis
from app.game.narrative import told
from app.game.state import Character, LogEntry, ObjectState, Playthrough

if TYPE_CHECKING:
    from app.game.engine import EngineContext


def chronicle_for(pt: Playthrough, viewers: list[str]) -> list[dict[str, Any]]:
    """D23: the adventure's chronicle as this screen may read it (same audience rule as the log; a device with
    several heroes sees each one's private lines once, without the neutral copy)."""
    from app.game.engine import log_visible_any
    return [dict(c) for c in pt.chronicle if log_visible_any(c["audience"], viewers)]


def visible_logs(logs: Iterable[LogEntry], viewer: str) -> list[dict[str, Any]]:
    """viewer: 'public' | 'gm' | 'hero:<id>'."""
    from app.game.engine import log_visible
    return [e.model_dump(mode="json") for e in logs if log_visible(e.audience, viewer)]


def _explored(pt: Playthrough, scene: str | None, x: int | None, y: int | None) -> bool:
    return vis.cell_explored(pt, scene, x, y)


def _char_visible(pt: Playthrough, ch: Character) -> bool:
    return vis.character_visible(pt, ch)


def _obj_visible(pt: Playthrough, o: ObjectState) -> bool:
    return vis.object_visible(pt, o)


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
            **({"equipped": dict(ch.equipped), "revive_left": ch.revive_left,
                # the computer controls this hero (its phone was revoked mid-game): never a device id
                "by_pc": ch.controller == "pc"} if ch.side == "hero" else {})}


def hero_look(ctx: "EngineContext", ch: Character) -> str | None:
    """Which ready-made hero this one looks like: the id of the template the seat took (everybody at the table saw that
    choice). A hero made by hand looks like the only template of the campaign with the same class; with none or several
    of them nothing is guessed — the screen shows its own substitute."""
    if ch.template_id:
        return ch.template_id
    defs = ctx.catalog.defs
    ids = ctx.version.campaign.party.hero_templates or sorted(k for k, d in defs.items() if d.kind == "hero_template")
    same = [k for k in ids if getattr(defs.get(k), "class_id", None) == ch.class_id]
    return same[0] if ch.class_id and len(same) == 1 else None


def _hero_public(pt: Playthrough, ctx: "EngineContext", hero_id: str) -> dict[str, Any]:
    """A hero card plus ``revive`` (audit F07): {available, possible, reason, attempts_left} from the engine's one
    rule (``engine.revive_status``) — the UI offers a revive only when the server says it can happen — and ``look``,
    the public key of its picture."""
    from app.game.engine import revive_status
    ch = pt.characters[hero_id]
    return {**_char_public(ch), "look": hero_look(ctx, ch), "revive": revive_status(pt, ctx, hero_id)}


def _obj_public(ctx: "EngineContext", o: ObjectState) -> dict[str, Any]:
    d = ctx.catalog.defs.get(o.ref)
    out: dict[str, Any] = {"id": o.id, "ref": o.ref, "name": d.name if d else o.ref, "kind": o.kind,
                           "subtype": getattr(d, "subtype", None), "x": o.x, "y": o.y, "state": o.state,
                           "looted": o.looted,
                           # D26: the one spatial rule — passability comes from the definition's blocks_movement for
                           # the current state (never from the hero, the turn or a click)
                           "blocks": bool(getattr(d, "blocks_movement", {}).get(o.state, False))}
    states = getattr(d, "states", [])
    if o.kind == "world_object" and ("open" not in states or o.state == "open") and getattr(d, "subtype", "") == "container":
        out["contents"] = list(o.contents)
    return out


def _quest_public(ctx: "EngineContext", qid: str, q: dict[str, Any], gm: bool) -> dict[str, Any]:
    """D38: a quest is shown by its pinned definition (this campaign version): name, goal (type, target by name,
    count, real progress), status — never the technical id as the title."""
    out: dict[str, Any] = {"id": qid, **{k: v for k, v in q.items() if k != "hero" or gm}}
    d = ctx.catalog.defs.get(qid)
    if d is not None:
        out["name"] = d.name
        # U08: the journal entry — description, where to look next, what the completion changed; never the id, never
        # an unrevealed future (hint/done_text are the author's player-facing words for this quest only)
        out["description"] = d.flavor or None
        out["optional"] = bool(getattr(d, "optional", True))
        if q.get("status") == "active" and getattr(d, "hint", ""):
            out["hint"] = d.hint
        if q.get("status") == "done" and getattr(d, "done_text", ""):
            out["done_text"] = d.done_text
        obj = getattr(d, "objective", None)
        if obj is not None:
            ref = obj.target or obj.group
            td = ctx.catalog.defs.get(ref) if ref else None
            prog = q.get("progress")
            out["goal"] = {"type": obj.type, "target": td.name if td is not None else None, "count": obj.count,
                           "done": prog if type(prog) is int else None,
                           "instruction": obj.instruction or None}
    return out


def _quest_visible(q: dict[str, Any], viewer: str) -> bool:
    if viewer == "gm":
        return True
    if not q.get("secret"):
        return True
    return viewer.startswith("hero:") and q.get("hero") == viewer[5:]


def _combat_order(pt: Playthrough, gm: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"id": h, "side": "hero"} for h in sparring.order(pt) if pt.characters[h].alive]
    for eid in pt.enemy_order:
        e = pt.characters.get(eid)
        if e is None or not e.alive or not e.engaged or e.pos.scene != pt.scene:
            continue
        if not gm and not _char_visible(pt, e):
            continue
        out.append({"id": eid, "side": "enemy"})
    return out


def _scene_name(ctx: "EngineContext", sid: str) -> str | None:
    return next((sc.name for sc in ctx.version.campaign.scenes if sc.id == sid), None)


def _entered(pt: Playthrough, sid: str) -> bool:
    ss = pt.scenes.get(sid)
    return bool(ss and ss.entered)


def _pause_public(pt: Playthrough, ctx: "EngineContext") -> dict[str, Any] | None:
    p = pt.pause
    if p is None:
        return None
    out: dict[str, Any] = {"kind": p.kind, "id": p.id, "awaiting": list(p.awaiting)}
    if p.kind == "narrative":          # the narration is public once it is activated
        out.update(text_id=p.data.get("text_id"), text=p.data.get("text", ""), audio=p.data.get("audio"))
    elif p.kind == "transition":
        t = next((t for t in ctx.version.campaign.transitions if t.id == p.id), None)
        dest = None if t is None else (t.from_scene if p.data.get("reverse") else t.to_scene)
        out["by"] = p.data.get("by")
        out["proposal"] = p.data.get("proposal")
        out["consented"] = list(p.data.get("consented", []))
        out["required"] = list(p.data.get("required", []))
        out["to_scene_name"] = _scene_name(ctx, dest) if dest and _entered(pt, dest) else None
    return out


def _exits(pt: Playthrough, ctx: "EngineContext", viewer: str) -> list[dict[str, Any]]:
    from app.game.engine import Tx, condition_ok
    if pt.scene is None:
        return []
    m = ctx.map_for(ctx.scene_def(pt.scene))
    pts = {p.id: p for p in m.points}
    gm = viewer == "gm"
    if viewer.startswith("hero:"):
        judges = [pt.characters[viewer[5:]]]
    else:
        judges = [h for h in pt.hero_chars() if h.alive]
    from app.game.engine import party_at_exit
    tx = Tx(pt, ctx)   # read-only use
    out = []
    for t in ctx.version.campaign.transitions:
        if t.from_scene == pt.scene:
            pid, dest = t.from_point, t.to_scene
        elif t.two_way and t.to_scene == pt.scene:
            pid, dest = t.to_point, t.from_scene
        else:
            continue
        p = pts.get(pid)
        cell = (p.cell.x, p.cell.y) if p is not None and p.cell is not None else None
        if not gm and cell is not None and not _explored(pt, pt.scene, *cell):
            continue
        near, far = party_at_exit(tx, t, t.from_scene != pt.scene)
        out.append({"transition": t.id, "point": pid, "x": cell[0] if cell else None, "y": cell[1] if cell else None,
                    "party_near": near, "party_far": far,
                    "to_scene_name": _scene_name(ctx, dest) if gm or _entered(pt, dest) else None,
                    "condition_met": any(condition_ok(tx, t.condition, h) for h in judges) if judges
                    else condition_ok(tx, t.condition, None),
                    **({"to_scene": dest} if gm else {})})
    return out


def _per_hero_exits(pt: Playthrough, ctx: "EngineContext", view: dict[str, Any], mine: list[str]) -> None:
    """A device controlling several heroes gets the view of the first one; an exit's condition (an item, a stat) is
    judged per hero: ``condition_met_by`` = {hero id: bool} for every hero this device controls, by the same rule the
    engine applies when that hero travels (``condition_met`` stays for compatibility). F20: ``can_pass`` = the living
    heroes of the party the exit lets through (no item named), so a refusal can say whom to hand the turn to."""
    from app.game.engine import Tx, condition_ok
    tx = Tx(pt, ctx)   # read-only use
    trans = {t.id: t for t in ctx.version.campaign.transitions}
    party = [h.id for h in pt.hero_chars() if h.alive]
    for e in view.get("exits", []):
        t = trans.get(e.get("transition"))
        if t is not None:
            e["condition_met_by"] = {h: condition_ok(tx, t.condition, pt.characters[h]) for h in mine}
            # F20: who of the party may take this exit (the engine judges the hero who travels). A player is told WHO
            # to hand the turn to — never what lies in another hero's bag; the shared display never gets it
            e["can_pass"] = [h for h in party if condition_ok(tx, t.condition, pt.characters[h])]


def _deliveries(pt: Playthrough, ctx: "EngineContext", view: dict[str, Any], mine: list[str]) -> None:
    """E3: a «deliver» goal is closed by a command, so its card says for every hero of this device whether the thing
    can be handed over right here (``deliver_by`` = {hero: {allowed, reason}}); nothing is told about other bags."""
    from app.game import quests as quests_mod
    from app.game.engine import Tx
    tx = None
    for q in view.get("quests", []):
        if q.get("status") == "active" and q.get("objective") == "deliver":
            tx = tx or Tx(pt, ctx)          # read-only use
            q["deliver_by"] = {h: quests_mod.deliver_status(tx, h, q["id"]) for h in mine
                               if not q.get("secret") or pt.quests[q["id"]].get("hero") == h}


def _quest_controls(pt: Playthrough, ctx: "EngineContext", view: dict[str, Any], gm: bool) -> None:
    """F01: whether a quest may be dropped (``abandon``) / failed by the GM (``gm_fail``, GM view only) right now and
    why not — {allowed, reason}; reason ``quest_required_for_ending`` when no ending would be reachable without it.
    The server refuses the command by the same rule; the client only shows it."""
    from app.game import quests as quests_mod
    for q in view.get("quests", []):
        q["abandon"] = quests_mod.abandon_status(pt, ctx, q["id"])
        if gm:
            q["gm_fail"] = quests_mod.gm_fail_status(pt, ctx, q["id"])


def _end_blocked(pt: Playthrough) -> str | None:
    """P5/P6: why the active hero cannot press "end turn" right now (None = it can), from the same state the
    engine checks — the client never guesses: a pause, a check waiting for dice, an open conversation (it is
    finished or left first, D08/D32) or a turn already ending after a meaningful check."""
    if pt.outcome is not None or not pt.started:
        return "over"
    if pt.turn.side != "heroes" or pt.turn.active is None:
        return "not_your_turn"
    if pt.pause is not None:
        return "paused"
    if pt.pending is not None:
        return "check_pending"
    if (pt.world.get("dialogue") or {}).get("active"):
        return "dialogue_active"
    if pt.turn.acted:
        return "turn_ending"
    return None


def _check_subject_name(pt: Playthrough, ctx: "EngineContext", p: Any, gm: bool) -> str | None:
    """Night task §2: what a pending (physical) check is about — the visible character (adversary, ally or the
    conversation partner) or object, or the item/ability used. Never names a hidden character or object."""
    from app.game.combat import check_subject
    s = check_subject(p, pt)
    for k in ("against", "on", "npc"):
        if k in s:
            c = pt.characters.get(s[k])
            return c.name if c is not None and (gm or _char_visible(pt, c)) else None
    if "object" in s:
        ss = pt.scenes.get(pt.scene or "")
        o = ss.objects.get(s["object"]) if ss is not None else None
        if o is None or (not gm and not _obj_visible(pt, o)):
            return None
        d = ctx.catalog.defs.get(o.ref)
        return d.name if d is not None else None
    for k in ("item", "ability"):
        if k in s and (d := ctx.catalog.defs.get(s[k])) is not None:
            return d.name
    return None


def _names(ctx: "EngineContext", view: dict[str, Any], pt: Playthrough | None = None) -> dict[str, dict[str, Any]]:
    refs: set[str] = set()
    people = list(view.get("heroes", [])) + list(view.get("enemies", [])) + list(view.get("npcs", []))
    if view.get("me"):
        people.append(view["me"])
    for c in people:
        refs.update(x for x in (c.get("ref"), c.get("class_id")) if x)
        refs.update(v for v in (c.get("equipped") or {}).values() if v)
        refs.update(st["effect"] for st in c.get("statuses", []) if st.get("effect"))
    me = view.get("me") or {}
    for key in ("inventory", "abilities", "permanent_effects"):
        refs.update(me.get(key, []))
    for o in view.get("objects", []):
        refs.add(o["ref"])
        refs.update(o.get("contents", []))
    out = {}
    npc_icons = {} if pt is None else {
        pt.characters[cid].ref: rec["icon"] for cid, rec in sorted((pt.world.get("npc") or {}).items())
        if rec.get("icon") and cid in pt.characters and pt.characters[cid].pos.scene == pt.scene}
    for r in sorted(refs):
        d = ctx.catalog.defs.get(r)
        if d is not None:
            out[r] = {"name": d.name, "icon": d.media.icon, "kind": d.kind}
            for k in ("subtype", "slot", "category"):        # what kind of thing it is: the UI's own pictogram
                if getattr(d, k, None):
                    out[r][k] = getattr(d, k)
            if pt and pt.campaign_id == "witches_spoon":
                from app.game.spoon import scene_icon
                out[r]["icon"] = scene_icon(pt.flags, r, d.media.icon)
            if pt and npc_icons.get(r):         # op ``npc_state`` gave the NPC on this scene another picture
                out[r]["icon"] = npc_icons[r]
            if d.flavor:        # D28: the player-facing line; the technical description never leaves the Workshop
                out[r]["flavor"] = d.flavor
    return out


def _world(pt: Playthrough, role: str, hero_id: str | None = None, mine: list[str] | None = None) -> dict[str, Any] | None:
    try:
        from app.game.world_systems import world_view_fragments
    except ImportError:  # pragma: no cover - WORLD modules absent
        return None
    return world_view_fragments(pt, role, hero_id, mine)  # type: ignore[arg-type]


# Night task §3: the map's look is drawn by the client from the engine's own geometry (no art invented beyond it).
# The theme is a closed list derived from the map's tags, first match wins (indoor before outdoor).
_THEMES = (("stone", {"dungeon", "tower", "library", "crypt", "cave"}), ("wood", {"indoor", "mill", "inn", "house"}),
           ("ruins", {"ruins"}), ("village", {"village"}), ("forest", {"forest", "bog", "swamp"}), ("arena", {"arena"}))


def map_theme(tags: Iterable[str]) -> str:
    t = set(tags)
    for theme, keys in _THEMES:
        if t & keys:
            return theme
    return "field"


def _terrain(m: Any, explored: list[str], gm: bool) -> dict[str, Any] | None:
    """{theme, walls}: walls are the static mask's blocked cells, only where explored (the GM sees all) — the shape
    of an unexplored area never leaves the server."""
    if m.grid is None:
        return None
    seen = (lambda x, y: True) if gm or not explored else (lambda x, y: explored[y][x] == "1")
    walls = ["".join("#" if ch == "#" and seen(x, y) else "." for x, ch in enumerate(row)) for y, row in enumerate(m.blocked)]
    return {"theme": map_theme(m.tags), "walls": walls}


def public_view(pt: Playthrough, ctx: "EngineContext", logs: Iterable[LogEntry] = (), _viewer: str = "public") -> dict[str, Any]:
    gm = _viewer == "gm"
    pt = pt if gm else told(pt)
    scene = None
    if pt.scene is not None:
        sd = ctx.scene_def(pt.scene)
        m = ctx.map_for(sd)
        ss = pt.scenes[pt.scene]
        scene = {"id": sd.id, "name": sd.name, "map": m.id, "image": m.image,
                 "grid": m.grid.model_dump(mode="json") if m.grid else None,
                 "explored": list(ss.explored), "atmosphere": ss.atmosphere, "terrain": _terrain(m, ss.explored, gm),
                 "ambience": list(sd.ambience)}
        if pt.campaign_id == "witches_spoon":
            new = m.id.endswith(".n33")      # the 0.3.3 staging; a save on the first edition keeps its own score
            if sd.id == "dawn":
                scene["score"] = "road" if pt.flags.get("ban") else "home"
            elif sd.id == "hill" and new and pt.flags.get("ritual") and not pt.flags.get("resolved"):
                scene["score"] = "ritual"
            elif sd.id in ("slope", "hill") and pt.flags.get("alarm") and not pt.flags.get("access"):
                scene["score"] = "alarm"
            elif sd.id == "mill" and new and (pt.flags.get("free") or pt.flags.get("wheel")):
                scene["score"] = "quiet" if pt.flags.get("free") else "turning"
    chars = [c for c in pt.characters.values() if c.pos.scene == pt.scene and (gm or _char_visible(pt, c))]
    active = pt.turn.active
    if active and not gm and active in pt.characters and not _char_visible(pt, pt.characters[active]):
        active = "hidden"
    pending = None
    if pt.pending is not None:
        p = pt.pending
        owner = p.context.get("private")
        if owner and not gm and _viewer != f"hero:{owner}":
            pending = {"check": p.id, "hero": p.hero, "private": True}      # D01: a secret answer's check
        else:
            pending = {"check": p.id, "hero": p.hero, "kind": p.kind, "stat": p.stat, "target": p.target,
                       "modifier": p.modifier, "dice": f"{p.dice_count}d{p.dice_sides}",
                       "subject_name": _check_subject_name(pt, ctx, p, gm)}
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
                 "movement_left": pt.turn.movement_left if active != "hidden" else None,
                 "acted": pt.turn.acted, "end_blocked": _end_blocked(pt),
                 # U18: the fixed order of this round in combat — living heroes, then the engaged enemies this viewer
                 # can see (a hidden ambusher is never listed for players)
                 **({"order": _combat_order(pt, gm)} if pt.combat else {})},
        "pause": _pause_public(pt, ctx),
        "pending": pending,
        "scene": scene,
        "heroes": [_hero_public(pt, ctx, h) for h in pt.heroes],
        "enemies": [_char_public(c) for c in chars if c.side == "enemy"],
        "npcs": [_char_public(c) for c in chars if c.side == "npc"],
        "objects": objects,
        "quests": [_quest_public(ctx, k, v, gm) for k, v in sorted(pt.quests.items()) if _quest_visible(v, _viewer)],
        "logs": visible_logs(logs, _viewer if _viewer != "public" else "public"),
        "chronicle": chronicle_for(pt, [_viewer]),
        "exits": _exits(pt, ctx, _viewer),
    }
    if _viewer == "public":
        view["world"] = _world(pt, "public")
        view["names"] = _names(ctx, view, pt)
    return view


def hero_view(pt: Playthrough, ctx: "EngineContext", hero_id: str, logs: Iterable[LogEntry] = (),
              controlled: Iterable[str] | None = None) -> dict[str, Any]:
    """``controlled``: heroes the viewing device controls (default: all heroes in solo, else only ``hero_id``)."""
    from app.game.engine import ability_options, hero_actions, interaction_options, item_options, legal_moves
    if hero_id not in pt.heroes:
        raise KeyError("unknown hero")
    pt = told(pt)
    view = public_view(pt, ctx, logs, _viewer=f"hero:{hero_id}")
    ch = pt.characters[hero_id]
    view["viewer"] = hero_id
    view["me"] = {
        **_hero_public(pt, ctx, hero_id),
        "inventory": list(ch.inventory),
        "abilities": list(ch.abilities),
        "ability_options": ability_options(pt, ctx, hero_id),     # D15: context/usable/reason from the server
        "item_options": item_options(pt, ctx, hero_id),           # D27: equip/unequip/use with concrete changes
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
    if controlled is None:
        controlled = list(pt.heroes) if pt.mode == "solo" else [hero_id]
    mine = [h for h in dict.fromkeys([hero_id, *controlled]) if h in pt.heroes]
    view["legal_moves_by_hero"] = {h: [list(c) for c in legal_moves(pt, ctx, h)] for h in mine}
    view["chronicle"] = chronicle_for(pt, [f"hero:{h}" for h in mine])
    # D17: the server's action set for every hero this device controls (the UI never guesses actions)
    view["actions_by_hero"] = {h: hero_actions(pt, ctx, h) for h in mine}
    view["abilities_by_hero"] = {h: ability_options(pt, ctx, h) for h in mine}
    _per_hero_exits(pt, ctx, view, mine)
    _deliveries(pt, ctx, view, mine)
    _quest_controls(pt, ctx, view, gm=False)
    for o in view["objects"]:
        o["actions"] = interaction_options(pt, ctx, hero_id, o["id"])
    view["world"] = _world(pt, "hero", hero_id, mine)
    view["names"] = _names(ctx, view, pt)
    p = pt.pending
    # the private roll of another hero of this same screen: ``pending`` names nothing of it, the dice are needed all the same
    ours = p is not None and (p.hero == hero_id or (p.hero in mine and bool(p.context.get("private"))))
    view["my_pending"] = ({"check": p.id, "kind": p.kind, "stat": p.stat, "target": p.target, "modifier": p.modifier,
                           "ones_fail": ctx.ruleset.combat.fumble == "min_roll_fail",
                           "dice_count": p.dice_count, "dice_sides": p.dice_sides}
                          if ours else None)
    return view


def gm_view(pt: Playthrough, ctx: "EngineContext", logs: Iterable[LogEntry] = ()) -> dict[str, Any]:
    view = public_view(pt, ctx, logs, _viewer="gm")
    for e in view["enemies"] + view["npcs"]:
        ch = pt.characters[e["id"]]
        e.update(hidden=ch.hidden, engaged=ch.engaged, effective_stats=fx.effective_stats(ctx, ch),
                 defense=fx.defense(ctx, ch))
        body = getattr(ctx.catalog.defs.get(ch.ref), "body", None)
        e["attacks"] = [{"index": i, "name": a.name, "stat": a.stat, "range": a.range, "damage": a.damage,
                         "accuracy": a.accuracy} for i, a in enumerate(body.attacks)] if body else []
    view["pause"] = pt.pause.model_dump(mode="json") if pt.pause else None
    view["enemy_control_requested"] = pt.enemy_control.requested
    view["state"] = pt.model_dump(mode="json", exclude={"rng_seed"})
    view["world"] = _world(pt, "gm")
    from app.game.engine import hero_actions, legal_moves
    view["actions_by_hero"] = {h: hero_actions(pt, ctx, h) for h in pt.heroes}     # D17: what each hero may do now
    # S2: a hero entered at this computer (its phone is lost, the party started without phones) walks from here
    view["legal_moves_by_hero"] = {h: [list(c) for c in legal_moves(pt, ctx, h)] for h in pt.heroes
                                   if pt.characters[h].controller == "pc"}
    _quest_controls(pt, ctx, view, gm=True)
    view["names"] = _names(ctx, view, pt)
    return view
