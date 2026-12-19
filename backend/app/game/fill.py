"""Dependency resolution and seeded group filling (master task §4.2, M03, U03, S7).

Order (reservation first, §4.2 steps 1–3):
1. ``resolve_dependencies`` lists what the campaign requires (open groups of doors/containers, tool
   groups, item conditions of transitions).
2. ``reserve`` makes every locked door/conditional transition obtainable: the geometric search of
   ``validate`` finds a door that is reached but never opened; a member of its group is placed as a
   pick-up inside the region reachable BEFORE that door (seeded placement that honours the mask,
   occupancy, reserves, mandatory paths and desired regions). Repeated until nothing is missing.
   Consumed keys are counted by the same search, so each consuming door gets its own key.
3. Fill the admissible remainder: container contents from their fill group, ``give_item`` gifts from
   groups, event pools from groups, and explicit ``GroupRequest`` placements within the capacity
   budgets. Candidates are only ``supported``, setting-compatible, not campaign-bound definitions;
   rejected candidates are explained, an empty pool is an ERROR.

Pinned placements are never touched. Every change is written to the campaign copy (the input campaign
and every MapDef stay unmodified): a change of a map base object is an override placement with its id.
Random choices use string-seeded RNGs per (seed, scene, purpose, object) so regenerating one scene
never shifts the others. ``regenerate_scene`` drops the regenerable layer of ONE scene (generated
placements + unpinned container contents; author placements and pinned ones stay) and refills only it.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Iterable

from app.game import rules as rules_mod
from app.game.capacity import category_of, compute_capacity, effective_placements, scene_usage
from app.game.catalog import Catalog, GroupDef, OpGiveItem, WorldObjectDef
from app.game.placement import PlaceRequest, place
from app.game.world import Campaign, Cell, Issue, MapDef, Placement, Scene

PICKUP_KINDS = ("item", "consumable", "weapon", "gear", "tool")


@dataclass(frozen=True)
class GroupRequest:
    """Place ``count`` members of ``group`` on ``scene`` (optionally inside the desired ``region``)."""
    scene: str
    group: str
    count: int = 1
    region: str | None = None


@dataclass(frozen=True)
class Dependency:
    scene: str | None
    ref: str                     # placement id or transition id
    kind: str                    # open | tool | condition
    group: str | None = None
    item: str | None = None
    consumes: bool = False


@dataclass
class FillResult:
    campaign: Campaign
    issues: list[Issue] = field(default_factory=list)
    changed_scenes: list[str] = field(default_factory=list)
    log: list[str] = field(default_factory=list)
    placed: list[str] = field(default_factory=list)      # placement ids created for explicit GroupRequests


# ------------------------------------------------------------------------------ candidates

def candidates(catalog: Catalog, group_id: str, setting: str, *, kinds: Iterable[str] | None = None,
               pickup_only: bool = False) -> tuple[list[str], list[str]]:
    """Usable members of a group for a campaign setting + human notes for every rejected member."""
    from app.game.validate import compatible_setting
    g = catalog.defs.get(group_id)
    if not isinstance(g, GroupDef):
        return [], [f"'{group_id}' is not a group in the library"]
    ok: list[str] = []
    notes: list[str] = []
    kinds = set(kinds) if kinds else None
    for mid in catalog.group_members(group_id):
        d = catalog.defs.get(mid)
        if d is None:
            notes.append(f"group {group_id}: member '{mid}' does not exist")
        elif d.status != "supported":
            notes.append(f"group {group_id}: '{d.name}' rejected (status {d.status})")
        elif not compatible_setting(d.setting, setting):
            notes.append(f"group {group_id}: '{d.name}' rejected (setting {d.setting}, campaign {setting})")
        elif getattr(d, "campaign_bound", False):
            notes.append(f"group {group_id}: '{d.name}' rejected (campaign-bound, never in a random pool)")
        elif kinds and d.kind not in kinds:
            notes.append(f"group {group_id}: '{d.name}' rejected (kind {d.kind} not allowed here)")
        elif pickup_only and not (d.kind in PICKUP_KINDS or getattr(d, "portable", False)):
            notes.append(f"group {group_id}: '{d.name}' rejected (cannot be picked up)")
        else:
            ok.append(mid)
    return ok, notes


def pool_candidates(catalog: Catalog, groups: Iterable[str], setting: str) -> tuple[list[str], list[str]]:
    out: list[str] = []
    notes: list[str] = []
    for g in groups:
        c, n = candidates(catalog, g, setting, kinds=("event",))
        out += [x for x in c if x not in out]
        notes += n
    return out, notes


# ------------------------------------------------------------------------------ dependencies

def resolve_dependencies(campaign: Campaign, maps: dict[str, MapDef], catalog: Catalog) -> list[Dependency]:
    from app.game.validate import map_key
    deps: list[Dependency] = []
    for s in campaign.scenes:
        m = maps.get(map_key(s.map_id, s.map_version))
        for p in effective_placements(s, m):
            d = catalog.defs.get(p.ref)
            its = getattr(d, "interactions", []) or []
            for it in its:
                g = it.open_group
                if p.open_group and it.action in ("unlock", "open") and (
                        it.open_group is not None or not any(x.open_group for x in its)):
                    g = p.open_group        # same rule as engine._group_for / validate._Model.group_of
                if g:
                    deps.append(Dependency(s.id, p.id, "open", group=g, consumes=it.consumes_key))
                if it.check and it.check.tool_required and it.check.tool_group:
                    deps.append(Dependency(s.id, p.id, "tool", group=it.check.tool_group))
    for t in campaign.transitions:
        if t.condition.has_item:
            deps.append(Dependency(t.from_scene, t.id, "condition", item=t.condition.has_item))
        if t.condition.has_item_in_group:
            deps.append(Dependency(t.from_scene, t.id, "condition", group=t.condition.has_item_in_group))
    return deps


# ------------------------------------------------------------------------------ helpers

def _rng(seed: int, *parts: object) -> random.Random:
    return random.Random("fill:" + ":".join(str(p) for p in (seed, *parts)))


def _local_id(base: str, taken: set[str]) -> str:
    b = re.sub(r"[^a-z0-9_.\-]", "-", base.lower())[:56].strip("-.") or "gen"
    if not b[0].isalnum():
        b = "g" + b
    i, cand = 1, b
    while cand in taken:
        i += 1
        cand = f"{b}-{i}"
    taken.add(cand)
    return cand


def _put(scene: Scene, p: Placement) -> Scene:
    ps = [x for x in scene.placements if x.id != p.id] + [p]
    return scene.model_copy(update={"placements": ps})


def _scene_ids(c: Campaign, m: MapDef | None, s: Scene) -> set[str]:
    return {p.id for p in effective_placements(s, m)} | {pt.id for pt in (m.points if m else [])} | \
           {r.id for r in (m.regions if m else [])}


def _important_cells(eff: Iterable[Placement], catalog: Catalog) -> list[Cell]:
    """Cells whose paths must stay free: doors, keys, mechanisms, story objects, transitions."""
    out: list[Cell] = []
    for p in eff:
        d = catalog.defs.get(p.ref)
        if p.cell is not None and isinstance(d, WorldObjectDef) and (
                d.portable or d.subtype in ("door", "key", "mechanism", "story_object", "transition")):
            out.append((p.cell.x, p.cell.y))
    return out


def _issue(level: str, code: str, msg: str, scene: str | None = None, ref: str | None = None) -> Issue:
    return Issue(level=level, code=code, message=msg, scene=scene, ref=ref)  # type: ignore[arg-type]


# ------------------------------------------------------------------------------ reservation

def reserve(campaign: Campaign, maps: dict[str, MapDef], catalog: Catalog, *, seed: int,
            ruleset: rules_mod.Ruleset | None = None, scenes: set[str] | None = None,
            max_rounds: int = 64, max_states: int = 4000) -> FillResult:
    """Place missing keys / condition items inside the region reachable before what needs them."""
    from app.game import validate as V
    rs = ruleset or rules_mod.BUILTIN
    c = campaign
    res = FillResult(c)
    if not c.start_scene or c.start_scene not in {s.id for s in c.scenes}:
        res.issues.append(_issue("error", "reserve_impossible", "no start scene: dependencies cannot be reserved"))
        return res
    tried: set[tuple] = set()
    checks_ok: set[tuple[str, str]] = set()    # keyed objects whose key cannot be placed: their check route counts
    for _ in range(max_rounds):
        # prefer_keys: a force/pick-lock check does not make a keyed door "solved" — its key is reserved first
        model = V._Model(c, maps, catalog, rs, opt=False, prefer_keys=True, checks_allowed_on=checks_ok)
        start_cell = model.points.get((c.start_scene, c.start_point or ""))
        if start_cell is None:
            start_cell = V.NOGRID if not model.scenes[c.start_scene].grid else None
        if start_cell is None:
            res.issues.append(_issue("error", "reserve_impossible", "start point missing: dependencies cannot be reserved"))
            break
        r = V._search(model, (c.start_scene, start_cell), max_states, story=False)
        need = _next_need(model, r, c)
        if need is None:
            break
        key = need[:3]
        if key in tried:
            res.issues.append(_issue("error", "reserve_failed", f"could not make '{need[2]}' obtainable before it is needed",
                                     need[1], need[2]))
            break
        tried.add(key)
        n_issues = len(res.issues)
        c, ok = _reserve_one(c, maps, catalog, rs, model, need, seed, scenes, res)
        if not ok and need[0] == "door":
            o = next(o for o in model.scenes[need[1]].objs if o.pid == need[2])
            if any(it.check is not None for it in o.d.interactions):
                # the key cannot be placed, but a check route exists: not an error, keep searching past it
                failed = res.issues[n_issues:]
                del res.issues[n_issues:]
                res.issues.append(_issue("warning", "key_not_reserved",
                                         f"'{need[2]}': no key could be reserved ({'; '.join(i.message for i in failed)}); "
                                         "only its check route remains", need[1], need[2]))
                checks_ok.add((need[1], need[2]))
                tried.discard(key)
    res.campaign = c
    return res


def _next_need(model, r, c: Campaign) -> tuple | None:
    """First (deterministic) door reached but never opened, or conditional transition never usable."""
    order = {s.id: i for i, s in enumerate(c.scenes)}
    doors = []
    for (sid, pid), st in r.frontier.items():
        if (sid, pid) in r.opened:
            continue
        o = next(o for o in model.scenes[sid].objs if o.pid == pid)
        groups = sorted({g for it in getattr(o.d, "interactions", []) for g in [model.group_of(o, it)] if g})
        if (sid, pid) in model.checks_allowed_on:
            continue
        if groups:
            doors.append((order.get(sid, 99), pid, ("door", sid, pid, groups[0], st)))
    if doors:
        return sorted(doors, key=lambda x: (x[0], x[1]))[0][2]
    for t in c.transitions:
        cond = t.condition
        if not (cond.has_item or cond.has_item_in_group):
            continue
        st = r.tfrontier.get(t.id)
        if st is None:
            continue
        held = r.held
        if cond.has_item and cond.has_item in held:
            continue
        if cond.has_item_in_group and set(model.members(cond.has_item_in_group)) & held:
            continue
        return ("transition", t.from_scene, t.id, cond.has_item_in_group or cond.has_item, st, bool(cond.has_item))
    return None


def _reserve_one(c: Campaign, maps, catalog: Catalog, rs, model, need: tuple, seed: int,
                 scenes: set[str] | None, res: FillResult) -> tuple[Campaign, bool]:
    from app.game import validate as V
    kind, sid_need, ref, group_or_item, st = need[:5]
    exact_item = need[5] if kind == "transition" else False
    if exact_item:
        cands, notes = [group_or_item], []
    else:
        cands, notes = candidates(catalog, group_or_item, c.setting, pickup_only=True)
    if not cands:
        res.issues.append(_issue("error", "empty_pool", f"'{ref}' needs a member of {group_or_item}, but none can be "
                                 f"placed ({'; '.join(notes) or 'empty group'})", sid_need, ref))
        return c, False
    rng = _rng(seed, sid_need, "reserve", ref)
    item = rng.choice(sorted(cands))
    d = catalog.defs[item]
    region = model.region(V._W(st))
    order = [sid_need] + [s.id for s in c.scenes if s.id != sid_need]
    reasons: list[str] = []
    for sid in order:
        if sid not in region or (scenes is not None and sid not in scenes):
            continue
        s = next(x for x in c.scenes if x.id == sid)
        m = maps.get(V.map_key(s.map_id, s.map_version))
        if m is None:
            continue
        eff = effective_placements(s, m)
        targets: list[Cell] = _important_cells(eff, catalog)
        targets += [(p.cell.x, p.cell.y) for p in m.points if p.cell is not None]
        within = None if m.grid is None else set(region[sid]) - {V.NOGRID}
        req = PlaceRequest(ref=item, kinds=(d.kind,) + ((d.subtype,) if hasattr(d, "subtype") else ()),
                           groups=(group_or_item,) if not exact_item else ())
        out = place(m, [req], existing=eff, seed=seed, ruleset=rs, targets=targets, within=within,
                    salt=f"reserve:{sid}:{ref}")
        if out.refusals:
            reasons.append(f"{s.name}: {out.refusals[0].message}")
            continue
        cell = out.cells[0]
        pid = _local_id(f"rk-{ref}", _scene_ids(c, m, s))
        p = Placement(id=pid, ref=item, cell=None if cell is None else {"x": cell[0], "y": cell[1]})
        scenes_new = [(_put(x, p) if x.id == sid else x) for x in c.scenes]
        res.log.append(f"reserved {item} for {ref} at {sid}:{cell}")
        if sid not in res.changed_scenes:
            res.changed_scenes.append(sid)
        return c.model_copy(update={"scenes": scenes_new}), True
    res.issues.append(_issue("error", "reserve_failed",
                             f"'{ref}' needs {group_or_item} before it, but no allowed reachable place was found"
                             + (f" ({'; '.join(reasons)})" if reasons else " (the reachable region is outside the scenes "
                                                                            "that may be changed)"), sid_need, ref))
    return c, False


# ------------------------------------------------------------------------------ remainder

def _fill_contents(c: Campaign, maps, catalog: Catalog, seed: int, scenes: set[str] | None, res: FillResult) -> Campaign:
    from app.game.validate import map_key
    new_scenes = []
    for s in c.scenes:
        if scenes is not None and s.id not in scenes:
            new_scenes.append(s)
            continue
        m = maps.get(map_key(s.map_id, s.map_version))
        for p in effective_placements(s, m):
            d = catalog.defs.get(p.ref)
            if not (isinstance(d, WorldObjectDef) and d.subtype == "container" and d.fill_group and d.fill_count):
                continue
            if p.pinned or p.contents:
                continue
            cands, notes = candidates(catalog, d.fill_group, c.setting, kinds=PICKUP_KINDS)
            for n in notes:
                res.issues.append(_issue("warning", "candidate_rejected", n, s.id, p.id))
            if not cands:
                res.issues.append(_issue("error", "empty_pool", f"container '{p.id}': fill group {d.fill_group} has no "
                                         f"usable member for a {c.setting} campaign", s.id, p.id))
                continue
            rng = _rng(seed, s.id, "contents", p.id)
            pool = sorted(cands)
            picks = rng.sample(pool, d.fill_count) if len(pool) >= d.fill_count else [rng.choice(pool) for _ in range(d.fill_count)]
            s = _put(s, p.model_copy(update={"contents": picks}))
            res.log.append(f"filled {s.id}:{p.id} with {picks}")
            if s.id not in res.changed_scenes:
                res.changed_scenes.append(s.id)
        new_scenes.append(s)
    return c.model_copy(update={"scenes": new_scenes})


def _resolve_gifts(c: Campaign, catalog: Catalog, seed: int, scenes: set[str] | None, res: FillResult) -> Campaign:
    new_scenes = []
    for s in c.scenes:
        if scenes is not None and s.id not in scenes:
            new_scenes.append(s)
            continue
        triggers = []
        for t in s.triggers:
            ops = []
            for i, op in enumerate(t.ops):
                if isinstance(op, OpGiveItem) and op.item is None and op.group:
                    cands, _ = candidates(catalog, op.group, c.setting, kinds=PICKUP_KINDS + ("world_object",))
                    if cands:
                        op = op.model_copy(update={"item": _rng(seed, s.id, "gift", t.id, i).choice(sorted(cands))})
                        if s.id not in res.changed_scenes:
                            res.changed_scenes.append(s.id)
                    else:
                        res.issues.append(_issue("error", "empty_pool", f"trigger '{t.id}' gives from group {op.group} "
                                                 "without usable member", s.id, t.id))
                ops.append(op)
            triggers.append(t.model_copy(update={"ops": ops}))
        new_scenes.append(s.model_copy(update={"triggers": triggers}))
    return c.model_copy(update={"scenes": new_scenes})


def resolve_pool(pool, catalog: Catalog, setting: str, rng: random.Random, issues: list[Issue], sid: str | None):
    """Concrete event list of a pool (explicit events + group draws up to ``size``); groups kept as record."""
    if pool is None:
        return None
    events = list(pool.events)
    if pool.groups:
        cands, notes = pool_candidates(catalog, pool.groups, setting)
        for n in notes:
            issues.append(_issue("warning", "candidate_rejected", n, sid, pool.id))
        cands = [e for e in sorted(cands) if e not in events]
        want = len(cands) if pool.size == 0 else max(0, pool.size - len(events))
        events += rng.sample(cands, min(want, len(cands)))
    if not events:
        issues.append(_issue("error", "empty_pool", f"event pool '{pool.id}' has no usable event", sid, pool.id))
    return pool.model_copy(update={"events": events})


def _fill_pools(c: Campaign, catalog: Catalog, seed: int, scenes: set[str] | None, res: FillResult) -> Campaign:
    new_scenes = []
    for s in c.scenes:
        if s.event_pool is not None and (scenes is None or s.id in scenes) and s.event_pool.groups:
            s = s.model_copy(update={"event_pool": resolve_pool(s.event_pool, catalog, c.setting,
                                                                  _rng(seed, s.id, "pool"), res.issues, s.id)})
            if s.id not in res.changed_scenes:
                res.changed_scenes.append(s.id)
        new_scenes.append(s)
    upd: dict = {"scenes": new_scenes}
    if scenes is None and c.global_events is not None and c.global_events.groups:
        upd["global_events"] = resolve_pool(c.global_events, catalog, c.setting, _rng(seed, "global", "pool"), res.issues, None)
    return c.model_copy(update=upd)


def _fill_requests(c: Campaign, maps, catalog: Catalog, rs, seed: int, requests: Iterable[GroupRequest],
                   scenes: set[str] | None, res: FillResult) -> Campaign:
    from app.game.validate import map_key
    for n, rq in enumerate(requests):
        if scenes is not None and rq.scene not in scenes:
            continue
        s = next((x for x in c.scenes if x.id == rq.scene), None)
        if s is None:
            res.issues.append(_issue("error", "scene_missing", f"fill request for missing scene '{rq.scene}'", None, rq.group))
            continue
        m = maps.get(map_key(s.map_id, s.map_version))
        if m is None:
            continue
        cands, notes = candidates(catalog, rq.group, c.setting)
        for note in notes:
            res.issues.append(_issue("warning", "candidate_rejected", note, s.id, rq.group))
        if not cands:
            res.issues.append(_issue("error", "empty_pool", f"group {rq.group} has no usable member for scene '{s.name}'",
                                     s.id, rq.group))
            continue
        capy = compute_capacity(m, rs)
        rng = _rng(seed, s.id, "request", n, rq.group)
        for k in range(rq.count):
            item = rng.choice(sorted(cands))
            d = catalog.defs[item]
            cat = category_of(d)
            if cat is not None and scene_usage(s, m, catalog)[cat] + 1 > capy.budgets[cat]:
                res.issues.append(_issue("warning", "capacity_refused",
                                         f"{rq.group}: {cat} budget of scene '{s.name}' is {capy.budgets[cat]} "
                                         f"({capy.accessible} accessible cells"
                                         + ("" if capy.geometry_verified else ", geometry not verified")
                                         + f"); {rq.count - k} more refused", s.id, rq.group))
                break
            eff = effective_placements(s, m)
            targets = _important_cells(eff, catalog)
            blocking = isinstance(d, WorldObjectDef) and bool(d.blocks_movement.get(d.initial_state, False))
            req = PlaceRequest(ref=item, kinds=(d.kind,) + ((d.subtype,) if hasattr(d, "subtype") else ()),
                               groups=(rq.group,), region=rq.region, blocking=blocking)
            out = place(m, [req], existing=eff, seed=seed, ruleset=rs, targets=targets, salt=f"req:{s.id}:{n}:{k}")
            if out.refusals:
                res.issues.append(_issue("warning", "placement_refused", out.refusals[0].message, s.id, rq.group))
                break
            cell = out.cells[0]
            pid = _local_id(f"gen-{rq.group}", _scene_ids(c, m, s))
            s = _put(s, Placement(id=pid, ref=item, cell=None if cell is None else {"x": cell[0], "y": cell[1]}))
            res.log.append(f"placed {item} on {s.id}:{cell}")
            res.placed.append(pid)
            if s.id not in res.changed_scenes:
                res.changed_scenes.append(s.id)
        c = c.model_copy(update={"scenes": [s if x.id == s.id else x for x in c.scenes]})
    return c


# ------------------------------------------------------------------------------ public

def fill_campaign(campaign: Campaign, maps: dict[str, MapDef], catalog: Catalog, *, seed: int | None = None,
                  requests: Iterable[GroupRequest] = (), ruleset: rules_mod.Ruleset | None = None,
                  scenes: set[str] | None = None, reserve_deps: bool = True, check: bool = False) -> FillResult:
    """Reservation-first fill of a draft (or of ``scenes`` only). Returns a NEW campaign; inputs untouched."""
    rs = ruleset or _ruleset(campaign)
    seed = campaign.seed if seed is None else seed
    c = campaign.model_copy(deep=True)
    res = FillResult(c)
    if reserve_deps:
        r = reserve(c, maps, catalog, seed=seed, ruleset=rs, scenes=scenes)
        c = r.campaign
        res.issues += r.issues
        res.log += r.log
        res.changed_scenes += [x for x in r.changed_scenes if x not in res.changed_scenes]
    c = _fill_contents(c, maps, catalog, seed, scenes, res)
    c = _resolve_gifts(c, catalog, seed, scenes, res)
    c = _fill_pools(c, catalog, seed, scenes, res)
    c = _fill_requests(c, maps, catalog, rs, seed, requests, scenes, res)
    res.campaign = c
    if check:
        from app.game.validate import validate_campaign
        res.issues += validate_campaign(c, maps, catalog, rs, published=False)
    return res


GENERATED_PREFIXES = ("gen-", "rk-")   # ids of placements created by fill (requests / reserved keys)


def strip_unpinned(campaign: Campaign, scene_id: str, maps: dict[str, MapDef] | None = None) -> Campaign:
    """Drop the regenerable layer of one scene.

    Removed: unpinned placements created by fill (ids ``gen-*`` / ``rk-*``). Cleared: contents of unpinned
    containers (an override of a map base object that only carried contents disappears). Kept: pinned
    placements and every other author placement (doors, NPCs, objects placed by hand stay where they are).
    """
    from app.game.validate import map_key
    out = []
    for s in campaign.scenes:
        if s.id != scene_id:
            out.append(s)
            continue
        m = (maps or {}).get(map_key(s.map_id, s.map_version))
        base = {o.id: o for o in (m.objects if m else [])}
        keep: list[Placement] = []
        for p in s.placements:
            if p.pinned:
                keep.append(p)
                continue
            if p.id.startswith(GENERATED_PREFIXES):
                continue
            if p.contents:
                p = p.model_copy(update={"contents": []})
                if base.get(p.id) == p:
                    continue
            keep.append(p)
        out.append(s.model_copy(update={"placements": keep}))
    return campaign.model_copy(update={"scenes": out})


def regenerate_scene(campaign: Campaign, scene_id: str, maps: dict[str, MapDef], catalog: Catalog, *, seed: int,
                     requests: Iterable[GroupRequest] = (), ruleset: rules_mod.Ruleset | None = None,
                     check: bool = True, keep_generated: bool = False) -> FillResult:
    """Explicit author action: regenerate the unpinned remainder of ONE scene; other scenes stay byte-identical.

    The remainder = generated placements + unpinned container contents (see ``strip_unpinned``).
    If a dependency elsewhere needed something that lived in this scene, it is re-reserved inside this
    scene when possible, otherwise an issue names it. ``check`` re-validates the whole campaign so the
    caller can keep the previous valid draft when errors appear.
    """
    if scene_id not in {s.id for s in campaign.scenes}:
        c = campaign.model_copy(deep=True)
        return FillResult(c, [_issue("error", "scene_missing", f"scene '{scene_id}' does not exist")])
    c = campaign.model_copy(deep=True)
    if not keep_generated:          # «add more» keeps the earlier generated layer and adds to it
        c = strip_unpinned(c, scene_id, maps)
    reqs = [r for r in requests if r.scene == scene_id]
    res = fill_campaign(c, maps, catalog, seed=seed, requests=reqs, ruleset=ruleset, scenes={scene_id}, check=check)
    if scene_id not in res.changed_scenes:
        res.changed_scenes.append(scene_id)
    return res


def bind_open_groups(campaign: Campaign, maps: dict[str, MapDef], catalog: Catalog) -> Campaign:
    """Make every door's open group explicit on its placement (pinned into the published version)."""
    from app.game.validate import map_key
    new_scenes = []
    for s in campaign.scenes:
        m = maps.get(map_key(s.map_id, s.map_version))
        for p in effective_placements(s, m):
            d = catalog.defs.get(p.ref)
            if p.open_group or not isinstance(d, WorldObjectDef):
                continue
            groups = sorted({it.open_group for it in d.interactions if it.open_group})
            if len(groups) == 1:
                s = _put(s, p.model_copy(update={"open_group": groups[0]}))
        new_scenes.append(s)
    return campaign.model_copy(update={"scenes": new_scenes})


def _ruleset(c: Campaign) -> rules_mod.Ruleset:
    try:
        return rules_mod.load(c.ruleset)
    except (KeyError, ValueError):
        return rules_mod.BUILTIN


__all__ = ["GroupRequest", "Dependency", "FillResult", "candidates", "pool_candidates", "resolve_dependencies",
           "reserve", "fill_campaign", "regenerate_scene", "strip_unpinned", "GENERATED_PREFIXES", "bind_open_groups", "resolve_pool"]
