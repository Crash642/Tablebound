"""Campaign validation before local publication (master task §5.3, M01/M05, U04).

Levels: ``error`` (publication refused), ``warning`` (may be published knowingly), ``ok`` (a check that
was actually performed and passed). Every issue names the scene and the placement/definition/transition
to open in the editor. ``blind=True`` anonymises messages (no names, ids, texts or places).

Two parts:

1. Structure: references and versions, supported definitions, unique names, start scene/point,
   transitions to real points, points/objects inside walls, texts, event pools, fill groups, quests.
2. Geometric dependency search (bounded, exact on its abstraction). A state is (position class,
   inventory multiset, object states, spent one-shot sources, flags, active/done quests). From a state
   every MONOTONE gain is applied to a fixpoint (flood fill over the mask with movement-blocking objects
   in their current state, two-way transitions, pick-ups, container contents, non-consuming interactions
   from an adjacent free cell, triggers, NPC dialogue options, quest activation/completion). Choices that
   can LOSE something are branches: one-way transitions, interactions that consume a key, setting a flag
   that some condition reads as absent, completing a quest that a condition reads as active.
   Mutually exclusive states are never merged; when the state budget is exhausted the result is
   ``analysis_limit`` (WARNING), never a false OK.
   A party can fail a risky check for good. More searches answer what then: one where nothing is gained by a check, and,
   when a required quest or every ending is lost there, one where each check may end either way (``checks="either"``).
   The story is refused only when some party is then left without any ending; an author's ending for those who failed is
   a way on.
   Facts the analysis cannot decide (stat requirements, hidden placements, unresolved fill contents or
   group gifts, dialogue-sourced triggers, event/real-world objectives) are evaluated twice: pessimistic
   (unknown = no) and optimistic (unknown = yes). Reachable pessimistically -> OK; unreachable even
   optimistically -> ERROR; otherwise WARNING "analysis limit".

Interpretation notes (stated for the engine owners): an interaction is available in every object state
unless the interaction declares ``from_states`` (future field, read defensively); container contents are
taken by an ``open``/``search``/``take`` interaction (or on access when the container has none); a
placement's ``open_group`` replaces the group of its interactions that have one (or ``unlock``); one
interaction's ops are gained once; enemies never block reachability (defeat is a possibility); a
movement-blocking state is never chosen by players.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Iterable

from pydantic import ValidationError

from app.game import rules as rules_mod
from app.game import sparring
from app.game.capacity import (
    Cell,
    adjacency,
    check_scene_capacity,
    effective_placements,
    flood,
    neighbours,
    static_free,
)
from app.game.catalog import (
    FLAG_OPS,
    AbilityDef,
    Catalog,
    ClassDef,
    Condition,
    ConsumableDef,
    DialogueDef,
    EffectDef,
    EnemyDef,
    EventDef,
    GearDef,
    GroupDef,
    HeroTemplateDef,
    NpcDef,
    OpSpar,
    QuestDef,
    WeaponDef,
    WorldObjectDef,
    normalize_name,
)
from app.game.world import Campaign, Issue, MapDef, Placement, Scene

ITEM_KINDS = ("item", "consumable", "weapon", "gear", "tool")


def live_nodes(dd: "DialogueDef") -> list:
    """Nodes a conversation can reach from its start by the options' `next` / `fail_next` links. A node nothing leads to is
    never shown, so its options can neither give nor set anything (they are not counted as ways forward)."""
    by = {n.id: n for n in dd.nodes}
    seen, todo = set(), [dd.start] if dd.start in by else ([dd.nodes[0].id] if dd.nodes else [])
    todo += [s.node for s in dd.starts]                 # 0.3.3: a later visit may open elsewhere
    while todo:
        nid = todo.pop()
        if nid in seen or nid not in by:
            continue
        seen.add(nid)
        todo += [n for o in by[nid].options for n in (o.next, o.fail_next) if n]   # U32: a failed check leads on too
    return [n for n in dd.nodes if n.id in seen]


def opening_lines(dd: "DialogueDef") -> list[tuple["Condition | None", frozenset[str]]]:
    """0.3.3: the lines a conversation may open with, in the order the engine tries them (``starts``, then the usual first
    one with the condition None), each with the nodes it leads to."""
    by = {n.id: n for n in dd.nodes}
    out: list[tuple[Condition | None, frozenset[str]]] = []
    for c, first in [*((s.condition, s.node) for s in dd.starts), (None, dd.start)]:
        seen: set[str] = set()
        todo = [first]
        while todo:
            nid = todo.pop()
            if nid not in seen and nid in by:
                seen.add(nid)
                todo += [n for o in by[nid].options for n in (o.next, o.fail_next) if n]
        out.append((c, frozenset(seen)))
    return out


def lasting(c: "Condition") -> bool:
    """A condition that stays true once it is (finished quests, flags): a line opened by it shuts the lines after it. A line
    of an active quest, a carried thing or a characteristic may close again, so it is never counted against the players."""
    return not (c.quest_active or c.has_item or c.has_item_in_group or c.stat_at_least or c.flag_absent or c.flags_none)


MAX_STATES = 20_000
FAILURE_STATES = 5_000                  # the search over both ends of every check multiplies the states: its own limit
BLAME_STATES = 500                      # which lost task shuts the way out: a short look from where the party is stuck
NOGRID: Cell = (-1, -1)


def map_key(map_id: str, version: int) -> str:
    return f"{map_id}@{version}"


def has_errors(issues: Iterable[Issue]) -> bool:
    return any(i.level == "error" for i in issues)


def compatible_setting(def_setting: str, campaign_setting: str) -> bool:
    return def_setting == campaign_setting or def_setting in ("any", "universal") or campaign_setting in ("any", "universal")


# ------------------------------------------------------------------------------ issue sink

BLIND_TEXT = {
    "key_behind_own_door": "A required passage can only be opened with something that lies behind it.",
    "key_in_one_way_branch": "A required item can be obtained only where the passage it opens is no longer reachable.",
    "key_missing": "A required passage has nothing that can open it.",
    "key_unreachable": "A required item lies in an unreachable place.",
    "key_hidden": "A required item is hidden and nothing in the campaign ever reveals it.",
    "hidden_never_revealed": "A hidden object can never be revealed, so players can never find or use it.",
    "transition_never_usable": "A passage the party reaches can never be used.",
    "ending_never_reached": "One of the endings can never be reached.",
    "scene_never_reached": "A scene can never be entered.",
    "no_terminal_reachable": "No ending of the story can be reached from the start.",
    "soft_lock": "Players can get stuck in a situation from which no ending can be reached.",
    "quest_target_before_activation": "A required task can only be completed before it is given.",
    "quest_unreachable": "A required task cannot be completed.",
    "quest_never_activated": "A required task is never given.",
    "dialogue_node_unreachable": "A part of a conversation is never reached, so its answers cannot be chosen.",
    "dialogue_line_shuts_gain": "A later opening line of a conversation closes an answer that gives something.",
    "analysis_limit": "Part of the campaign could not be fully checked automatically: this is not a proven dead end.",
    "failure_not_checked": "What awaits a party that fails a risky check could not be fully checked automatically: this is "
                           "not a proven dead end.",
    "quest_failure_has_ending": "A required task can be failed for good, but an ending can still be reached then.",
    "quest_count_too_high": "A task asks for more visits, answers or objects than the story can count.",
    "key_giver_gone": "A required item is given only by a character who leaves before anyone can talk to them.",
    "npc_gone_on_entry": "A character with something to give leaves before anyone can talk to them.",
    # audit F08
    "enemy_out_of_reach": "An enemy is walled off: no hero can ever reach it and it can never reach a hero.",
    "enemy_out_of_reach_required": "The target of a required task is walled off: nobody can ever fight it.",
    "container_never_opens": "A container nobody can ever open: what lies inside is out of reach.",
    "ending_needs_party_stats": "Every ending needs a hero with a higher characteristic than an allowed party may "
                                "have: restrict the party or add another way.",
    "ending_needs_check": "Every way to an ending passes a risky check that a party can fail for good.",
    "quest_needs_check": "A required task can be completed only after a risky check that a party can fail for good.",
    "quest_needs_party_stats": "A required task needs a hero with a higher characteristic than an allowed party may "
                               "have: restrict the party or add another way.",
    "point_in_wall": "A required point is placed inside a wall.",
    "trap_without_effect": "A trap does nothing when it is triggered.",
    "door_never_blocks": "A door never stops anybody, even when it is closed.",
    "enemy_ability_never_used": "An enemy never uses one of its abilities.",
    "empty_pool": "A random pool has no usable content.",
    "unsupported_definition": "The campaign uses content whose mechanics are not supported.",
    "reserve_failed": "A required item could not be placed where it is needed.",
    "capacity_refused": "Some generated content did not fit into a scene.",
    "placement_refused": "Some generated content could not be placed.",
    "candidate_rejected": "Some pool content does not fit the campaign and was left out.",
}


class _Sink:
    def __init__(self, campaign: Campaign | None, blind: bool):
        self.issues: list[Issue] = []
        self.blind = blind
        self.order = {s.id: i + 1 for i, s in enumerate(campaign.scenes)} if campaign else {}
        self._seen: set[tuple] = set()

    def add(self, level: str, code: str, message: str, scene: str | None = None, ref: str | None = None) -> None:
        key = (level, code, scene, ref, message)
        if key in self._seen:
            return
        self._seen.add(key)
        if self.blind:
            message = BLIND_TEXT.get(code, f"A check of type '{code}' reported a problem." if level != "ok"
                                     else f"Check '{code}' passed.")
            scene = f"scene-{self.order[scene]}" if scene in self.order else None
            ref = None
        self.issues.append(Issue(level=level, code=code, message=message, scene=scene, ref=ref))  # type: ignore[arg-type]


# ------------------------------------------------------------------------------ references

_REF_KEYS = {"ref", "item", "group", "effect", "encounter", "quest", "has_item", "has_item_in_group", "quest_active",
             "quest_done", "tool_group", "open_group", "fill_group", "loot_group", "reward_group", "target",
             "class_id", "abilities", "items", "equipped", "starting_items", "members", "dialogues", "events",
             "groups", "contents", "allowed_classes", "hero_templates", "weapon"}


_TARGET_WORDS = {"self", "ally", "enemy", "any_character", "area", "object", "party"}   # catalog.Target literals


def _walk_refs(obj: Any, out: set[str], key: str | None = None) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "target" and v in _TARGET_WORDS:
                continue            # an op/ability/consumable target kind, not a definition (Objective.target is)
            _walk_refs(v, out, k)
    elif isinstance(obj, list):
        for v in obj:
            _walk_refs(v, out, key)
    elif isinstance(obj, str) and key in _REF_KEYS:
        out.add(obj)


def direct_refs(c: Campaign, maps: dict[str, MapDef]) -> set[str]:
    """Definition ids the campaign itself references (placements, ops, conditions, quests, pools, party)."""
    out: set[str] = set()
    for s in c.scenes:
        m = maps.get(map_key(s.map_id, s.map_version))
        for p in effective_placements(s, m):
            _walk_refs(p.model_dump(mode="json"), out)
        for t in s.triggers:
            _walk_refs(t.model_dump(mode="json"), out)
        if s.event_pool:
            _walk_refs(s.event_pool.model_dump(mode="json"), out)
    for t in c.transitions:
        _walk_refs(t.model_dump(mode="json"), out)
    for q in c.quests:
        _walk_refs(q.model_dump(mode="json"), out)
    if c.global_events:
        _walk_refs(c.global_events.model_dump(mode="json"), out)
    party = c.party.model_dump(mode="json")
    _walk_refs(party, out)
    out.update(c.party.class_limits)
    return out


def party_defs(c: Campaign, catalog: Catalog) -> tuple[list[str], list[str]]:
    """Classes and hero templates the lobby may offer (temporary documented default, integrator 17.12):

    - ``party.allowed_classes`` empty -> every supported class compatible with the campaign setting;
      otherwise the listed classes that exist, are classes and are supported;
    - ``party.hero_templates`` empty -> every supported, setting-compatible template whose class is allowed;
      otherwise the listed templates that exist and are supported.
    """
    def usable(d, kind):
        return d is not None and d.kind == kind and d.status == "supported"
    if c.party.allowed_classes:
        classes = [x for x in c.party.allowed_classes if usable(catalog.defs.get(x), "class")]
    else:
        classes = sorted(d.id for d in catalog.defs.values()
                         if usable(d, "class") and compatible_setting(d.setting, c.setting))
    if c.party.hero_templates:
        templates = [x for x in c.party.hero_templates if usable(catalog.defs.get(x), "hero_template")]
    else:
        allowed = set(classes)
        templates = sorted(d.id for d in catalog.defs.values() if usable(d, "hero_template")
                           and compatible_setting(d.setting, c.setting) and d.class_id in allowed)
    return classes, templates


def _unwearable(catalog: Catalog, t: HeroTemplateDef) -> list[str]:
    """Things a ready-made hero is listed as wearing and the engine leaves in the bag (engine._wear)."""
    cls = catalog.defs.get(t.class_id)
    worn = [d for d in (catalog.defs.get(r) for r in t.equipped) if d is not None]      # a missing one: ref_missing
    out = [d.id for d in worn if not isinstance(d, (WeaponDef, GearDef)) or (
        isinstance(d, WeaponDef) and isinstance(cls, ClassDef) and d.category not in cls.weapon_categories)]
    if any(isinstance(d, WeaponDef) and d.two_handed and d.id not in out for d in worn):
        out += [d.id for d in worn if isinstance(d, GearDef) and d.slot == "shield"]
    return out


def _illegal_points(rs: rules_mod.Ruleset, catalog: Catalog, t: HeroTemplateDef) -> str | None:
    """Why the lobby leaves a ready-made hero out (play/lobby.template_problem): its points break the rules of a hero."""
    st, cls, got = rs.stats, catalog.defs.get(t.class_id), t.base_stats
    if set(got) != set(rules_mod.STATS) or any(not st.base_min <= v <= st.base_max for v in got.values()):
        return f"each of the six characteristics must be from {st.base_min} to {st.base_max}"
    if sum(got.values()) > st.budget:
        return f"{sum(got.values())} points are spent, {st.budget} are allowed"
    low = sorted(s for s, m in (cls.stat_mods if isinstance(cls, ClassDef) else {}).items() if got[s] + m < 0)
    return f"the penalty of the class is not covered: {', '.join(low)}" if low else None


def referenced_defs(c: Campaign, maps: dict[str, MapDef], catalog: Catalog, *,
                    expand_groups: bool = True) -> tuple[set[str], set[str]]:
    """(found, missing) definition ids reachable from the campaign, transitively through definitions.

    Includes the lobby's classes/templates (``party_defs``) with their abilities and starting items."""
    found: set[str] = set()
    missing: set[str] = set()
    classes, templates = party_defs(c, catalog)
    todo = deque(sorted(direct_refs(c, maps) | set(classes) | set(templates)))
    while todo:
        r = todo.popleft()
        if r in found or r in missing:
            continue
        d = catalog.defs.get(r)
        if d is None:
            missing.add(r)
            continue
        found.add(r)
        nxt: set[str] = set()
        dump = d.model_dump(mode="json")
        if isinstance(d, GroupDef):
            if not expand_groups:
                continue
            dump.pop("members", None)
            nxt.update(catalog.group_members(r))
        _walk_refs(dump, nxt)
        todo.extend(sorted(nxt - found - missing))
    return found, missing


# ------------------------------------------------------------------------------ structure

def _cell(p) -> Cell | None:
    return None if p.cell is None else (p.cell.x, p.cell.y)


def validate_map(m: MapDef, catalog: Catalog | None = None, ruleset: rules_mod.Ruleset | None = None,
                 *, blind: bool = False) -> list[Issue]:
    """Standalone map checks: points/objects in walls, regions, accessibility, base object refs."""
    sink = _Sink(None, blind)
    _map_checks(m, catalog, ruleset, sink, scene=None, required_points=None)
    return sink.issues


def _map_checks(m: MapDef, catalog: Catalog | None, ruleset, sink: _Sink, scene: str | None,
                required_points: set[str] | None) -> None:
    from app.game.capacity import accessible_cells
    if m.grid is None:
        sink.add("warning", "geometry_not_verified", f"map {m.id} has no grid: only structural checks", scene, m.id)
        return
    if m.free_cells() == 0:
        sink.add("error", "map_all_blocked", f"map {m.id}: every cell is blocked", scene, m.id)
        return
    if not any(p.kind in ("entry", "spawn") for p in m.points):
        sink.add("warning", "no_entry_point", f"map {m.id} has no entry/spawn point", scene, m.id)
    for p in m.points:
        c = _cell(p)
        mandatory = required_points is None and p.kind in ("entry", "exit") or (required_points is not None and p.id in required_points)
        if c is None:
            sink.add("error" if mandatory else "warning", "point_without_cell",
                     f"point '{p.id}' on grid map {m.id} has no cell", scene, p.id)
        elif m.is_blocked(*c):
            sink.add("error" if mandatory else "warning", "point_in_wall",
                     f"point '{p.id}' ({p.kind}) at {c} is inside a blocked cell", scene, p.id)
    acc, _ = accessible_cells(m, ruleset)
    for r in m.regions:
        cells = [c for rect in r.rects for c in rect.cells()]
        if any(x >= m.grid.cols or y >= m.grid.rows for x, y in cells):
            sink.add("error", "region_outside_grid", f"region '{r.id}' extends outside the grid", scene, r.id)
        elif not any(static_free(m, c) for c in cells):
            sink.add("error" if r.purpose == "area" else "warning", "region_in_wall",
                     f"region '{r.id}' covers only blocked cells", scene, r.id)
        elif not any(c in acc for c in cells):
            sink.add("warning", "region_inaccessible", f"region '{r.id}' is not reachable from the entries", scene, r.id)


def _structure(c: Campaign, maps: dict[str, MapDef], catalog: Catalog, rs: rules_mod.Ruleset, sink: _Sink,
               published: bool) -> bool:
    """Structural checks. Returns True when the geometry search can run (scenes, maps, start are sane)."""
    runnable = True
    scene_ids = [s.id for s in c.scenes]
    scenes = {s.id: s for s in c.scenes}
    if len(scene_ids) != len(set(scene_ids)):
        sink.add("error", "duplicate_scene", "two scenes share one id")
        runnable = False
    if not c.scenes:
        sink.add("error", "no_scenes", "the campaign has no scene")
        return False
    # maps
    for s in c.scenes:
        if map_key(s.map_id, s.map_version) not in maps:
            other = [k for k in maps if k.split("@")[0] == s.map_id]
            sink.add("error", "map_version_missing" if other else "map_missing",
                     f"scene '{s.name}' needs map {s.map_id} v{s.map_version}"
                     + (f" (available: {', '.join(other)})" if other else ""), s.id, s.map_id)
            runnable = False
    # required points (start + transition ends)
    required: dict[str, set[str]] = {s.id: set() for s in c.scenes}
    if c.start_scene:
        required.setdefault(c.start_scene, set()).add(c.start_point or "")
    for t in c.transitions:
        required.setdefault(t.from_scene, set()).add(t.from_point)
        required.setdefault(t.to_scene, set()).add(t.to_point)
    for s in c.scenes:
        m = maps.get(map_key(s.map_id, s.map_version))
        if m is not None:
            _map_checks(m, catalog, rs, sink, s.id, required.get(s.id, set()))
    # start
    if not c.start_scene or c.start_scene not in scenes:
        sink.add("error", "start_scene_missing", "the start scene is not set or does not exist", c.start_scene)
        runnable = False
    else:
        m = maps.get(map_key(scenes[c.start_scene].map_id, scenes[c.start_scene].map_version))
        if m is not None:
            pts = {p.id: p for p in m.points}
            if m.grid is not None:
                if not c.start_point or c.start_point not in pts:
                    sink.add("error", "start_point_missing", f"start point '{c.start_point}' is not a point of map {m.id}",
                             c.start_scene, c.start_point)
                    runnable = False
                elif _cell(pts[c.start_point]) is None or m.is_blocked(*_cell(pts[c.start_point])):  # type: ignore[misc]
                    runnable = False     # point_in_wall already reported
            elif c.start_point and c.start_point not in pts:
                sink.add("error", "start_point_missing", f"start point '{c.start_point}' is not a point of map {m.id}",
                         c.start_scene, c.start_point)
    # transitions
    for t in c.transitions:
        if t.activation == "auto":   # §1.2/D09: no silent teleport; the exit is played like every normal transition
            sink.add("warning", "transition_auto_as_consent",
                     f"transition '{t.id}': automatic activation is not supported — the party travels when every "
                     "living hero is at the exit and agrees", t.from_scene, t.id)
    tids = [t.id for t in c.transitions]
    if len(tids) != len(set(tids)):
        sink.add("error", "duplicate_transition", "two transitions share one id")
    for t in c.transitions:
        for sid, pid, end in ((t.from_scene, t.from_point, "source"), (t.to_scene, t.to_point, "target")):
            if sid not in scenes:
                sink.add("error", "transition_scene_missing", f"transition '{t.id}': {end} scene '{sid}' does not exist",
                         t.from_scene if t.from_scene in scenes else None, t.id)
                runnable = False
                continue
            m = maps.get(map_key(scenes[sid].map_id, scenes[sid].map_version))
            if m is not None and pid not in {p.id for p in m.points}:
                sink.add("error", "transition_point_missing",
                         f"transition '{t.id}': {end} point '{pid}' does not exist on map {m.id}", sid, t.id)
                runnable = False
        _cond_refs(t.condition, catalog, sink, t.from_scene, t.id)
        gate = catalog.defs.get(t.condition.quest_done or "")
        if isinstance(gate, QuestDef) and gate.optional:
            sink.add("error", "optional_quest_gates_way",
                     f"transition '{t.id}' opens only when '{gate.name}' is done, but that quest is optional: a party "
                     "that drops it could never go on — make it required or open the way otherwise", t.from_scene, t.id)
        for sid, pid, back in ((t.from_scene, t.from_point, False), (t.to_scene, t.to_point, True)):
            if back and not t.two_way or sid not in scenes:
                continue
            m = maps.get(map_key(scenes[sid].map_id, scenes[sid].map_version))
            pt = next((p for p in m.points if p.id == pid), None) if m is not None and m.grid is not None else None
            if pt is None or _cell(pt) is None:
                continue
            room = _gather_cells(scenes[sid], m, catalog, _cell(pt), adjacency(rs))   # type: ignore[arg-type]
            if room < c.party.max_heroes:
                sink.add("error", "exit_too_narrow",
                         f"transition '{t.id}': only {room} cells at point '{pid}' — a party of {c.party.max_heroes} "
                         "can never gather there to travel (every hero must stand on the point or one step from it)",
                         sid, t.id)
    # scenes: placements, triggers, narrative, pools
    text_ids = set(c.texts)
    for s in c.scenes:
        m = maps.get(map_key(s.map_id, s.map_version))
        pids = [p.id for p in s.placements]
        if len(pids) != len(set(pids)):
            sink.add("error", "duplicate_placement", f"scene '{s.name}' has two placements with one id", s.id)
        eff = effective_placements(s, m)
        by_id = {p.id: p for p in eff}
        for p in eff:
            _placement_checks(p, m, catalog, sink, s, c.setting)
        for n in s.narrative:
            if n.text_id not in text_ids:
                sink.add("error", "text_missing", f"narrative point '{n.id}' uses missing text '{n.text_id}'", s.id, n.id)
            _area_checks(n.area, m, sink, s.id, n.id)
            if n.who == "all" and n.area and m is not None and m.grid is not None:
                blocked = _blocking_cells(s, m, catalog)
                room = sum(1 for r in n.area for cc in r.cells() if static_free(m, cc) and cc not in blocked)
                if room < c.party.max_heroes:
                    sink.add("warning", "story_area_too_small",
                             f"narrative point '{n.id}' waits for the whole party in {room} free cells: a party of "
                             f"{c.party.max_heroes} never sees it", s.id, n.id)
        for t in s.triggers:
            if t.source == "object" and (t.object_id is None or t.object_id not in by_id):
                sink.add("error", "trigger_object_missing", f"trigger '{t.id}' watches missing object '{t.object_id}'", s.id, t.id)
            if t.source == "area" and not t.area:
                sink.add("error", "trigger_area_missing", f"area trigger '{t.id}' has no area", s.id, t.id)
            _area_checks(t.area, m, sink, s.id, t.id)
            _cond_refs(t.condition, catalog, sink, s.id, t.id)
            _ops_checks(t.ops, catalog, sink, s.id, t.id, text_ids)
        if m is not None and m.grid is not None:
            _spawn_fit_checks(s, m, eff, catalog, rs, c.party.max_heroes, sink)
        if s.event_pool is not None:
            _pool_checks(s.event_pool, catalog, sink, s.id, c.setting)
        if m is not None:
            for i in check_scene_capacity(s, m, catalog, rs):
                if i.code == "capacity_exceeded":
                    sink.add(i.level, i.code, i.message, i.scene, i.ref)
    if c.global_events is not None:
        _pool_checks(c.global_events, catalog, sink, None, c.setting)
    # quests
    for q in c.quests:
        d = catalog.defs.get(q.quest)
        if not isinstance(d, QuestDef):
            sink.add("error", "quest_missing", f"quest binding refers to missing quest '{q.quest}'", q.scene, q.quest)
        if q.assigned_to == "hero_slot" and q.hero_slot is None:
            sink.add("error", "quest_slot_missing", f"secret motive '{q.quest}' has no hero slot", q.scene, q.quest)
        if q.scene is not None and q.scene not in scenes:
            sink.add("error", "quest_scene_missing", f"quest '{q.quest}' names missing scene '{q.scene}'", None, q.quest)
    # party
    for cl in list(c.party.allowed_classes) + list(c.party.class_limits):
        if catalog.defs.get(cl) is None or catalog.defs[cl].kind != "class":
            sink.add("error", "class_missing", f"party rules name unknown class '{cl}'", None, cl)
    for ht in c.party.hero_templates:
        if catalog.defs.get(ht) is None or catalog.defs[ht].kind != "hero_template":
            sink.add("error", "hero_template_missing", f"party rules name unknown hero template '{ht}'", None, ht)
    classes, templates = party_defs(c, catalog)
    for ht in templates:
        for r in _unwearable(catalog, catalog.defs[ht]):
            sink.add("warning", "hero_kit_unwearable", f"the ready-made hero '{catalog.defs[ht].name}' cannot wear "
                     f"'{catalog.defs[r].name}': it will stay in the bag", None, ht)
        why = _illegal_points(rs, catalog, catalog.defs[ht])
        if why is not None:
            sink.add("warning", "hero_points_illegal", f"the lobby will not offer the ready-made hero "
                     f"'{catalog.defs[ht].name}': {why}", None, ht)
        elif catalog.defs[ht].class_id not in classes:
            sink.add("warning", "hero_class_not_allowed", f"the lobby will not offer the ready-made hero "
                     f"'{catalog.defs[ht].name}': the campaign does not allow its class", None, ht)
    if not classes:
        if not any(d.kind == "class" and d.status == "supported" for d in catalog.defs.values()):
            sink.add("error", "no_class", "the library has no supported class: no hero can be created")
        elif c.kind == "story":
            sink.add("warning", "no_class", f"no supported class is allowed for this {c.setting} campaign: "
                     "the lobby will offer no class")
    # story ending
    if c.kind == "story" and not any(s.role == "terminal" or s.outcome is not None for s in c.scenes):
        sink.add("error", "no_terminal_scene", "a story campaign needs at least one terminal scene (outcome)")
    for s in c.scenes:      # D05: an ending must say how it ends (victory / defeat / neutral), never None
        if s.role == "terminal" and s.outcome is None:
            sink.add("error", "terminal_without_outcome",
                     f"terminal scene '{s.name}' has no outcome: choose victory, defeat or neutral", s.id, s.id)
    # references, statuses, names
    found, missing = referenced_defs(c, maps, catalog)
    for r in sorted(missing):
        sink.add("error", "ref_missing", f"definition '{r}' is referenced but does not exist in the library", None, r)
    _gift_checks(c, found, catalog, sink, maps)
    _target_checks(c, found, catalog, sink)
    _removal_checks(c, maps, found, catalog, sink)
    _ending_exclusivity(c, maps, catalog, sink)
    used, _ = referenced_defs(c, maps, catalog, expand_groups=False)
    for r in sorted(used):
        d = catalog.defs[r]
        idle = idle_card(d, catalog)
        if idle is not None:
            sink.add("warning", *idle, None, r)
        if d.status != "supported":
            sink.add("error" if published else "warning", "unsupported_definition",
                     f"'{d.name}' ({r}) has status {d.status}: only supported mechanics can be published", None, r)
    names: dict[str, str] = {}
    for r in sorted(found):
        key = normalize_name(catalog.defs[r].name)
        if key in names and names[key] != r:
            sink.add("error", "duplicate_name", f"'{catalog.defs[r].name}' is used by {names[key]} and {r}", None, r)
        names.setdefault(key, r)
    return runnable


def _find_ops(obj: Any, op: str, key: str, out: list[str]) -> None:
    """Every ``key`` value of the ops named ``op`` anywhere in a dumped definition (interactions, dialogue options
    and their fail ops, quest rewards, triggers...)."""
    if isinstance(obj, dict):
        if obj.get("op") == op and isinstance(obj.get(key), str):
            out.append(obj[key])
        for v in obj.values():
            _find_ops(v, op, key, out)
    elif isinstance(obj, list):
        for v in obj:
            _find_ops(v, op, key, out)


def _find_op_dicts(obj: Any, op: str, out: list[dict[str, Any]]) -> None:
    if isinstance(obj, dict):
        if obj.get("op") == op:
            out.append(obj)
        for v in obj.values():
            _find_op_dicts(v, op, out)
    elif isinstance(obj, list):
        for v in obj:
            _find_op_dicts(v, op, out)


def _placed(s: Scene, maps: dict[str, MapDef]) -> list[Placement]:
    m = maps.get(f"{s.map_id}@{s.map_version}")
    return [*(m.objects if m is not None else []), *s.placements]


def _target_checks(c: Campaign, found: set[str], catalog: Catalog, sink: _Sink) -> None:
    """An op whose target the engine cannot resolve is refused at the table (``effects._targets``): the trap does
    nothing, the event never comes. A warning and not an error: the library offered such cards itself (the gas traps
    before 0.3.3), and an author who edited one of them must still be able to publish."""
    from app.game.world_ops import SUPPORTED_TARGETS
    sources: list[tuple[str | None, Any]] = [(None, c.model_dump(mode="json"))]
    sources += [(r, catalog.defs[r].model_dump(mode="json")) for r in sorted(found) if r in catalog.defs]
    for ref, data in sources:
        for op in ("damage", "heal", "apply_effect", "remove_effect"):
            targets: list[str] = []
            _find_ops(data, op, "target", targets)
            for t in sorted(set(targets) - set(SUPPORTED_TARGETS)):
                sink.add("warning", "op_target_unsupported",
                         f"'{ref or c.name}': the engine cannot apply '{op}' to target '{t}': nothing would happen",
                         None, ref)


def _gift_checks(c: Campaign, found: set[str], catalog: Catalog, sink: _Sink, maps: dict[str, MapDef]) -> None:
    """A give_item must hand over something a hero can carry: furniture (a world object that is not portable)
    would vanish into an inventory that cannot hold it, and a quest waiting for it could never be finished."""
    sources: list[tuple[str | None, Any]] = [(None, c.model_dump(mode="json"))]
    sources += [(r, catalog.defs[r].model_dump(mode="json")) for r in sorted(found) if r in catalog.defs]
    for ref, data in sources:
        items: list[str] = []
        _find_ops(data, "give_item", "item", items)
        for item in sorted(set(items)):
            d = catalog.defs.get(item)
            if isinstance(d, WorldObjectDef) and not d.portable:
                sink.add("error", "give_item_not_portable",
                         f"'{ref or c.name}' gives '{d.name}' ({item}), a world object a hero cannot carry", None,
                         ref or item)
        people: list[dict[str, Any]] = []
        _find_op_dicts(data, "npc_state", people)
        for op in people:
            scenes = [x for x in c.scenes if op.get("scene") in (None, x.id)]
            if not any(p.id == op["npc"] and isinstance(catalog.defs.get(p.ref), NpcDef)
                       for x in scenes for p in _placed(x, maps)):
                sink.add("error", "npc_state_target_missing",
                         f"'{ref or c.name}' changes the presence of '{op['npc']}', which is not an NPC placed on "
                         f"{op.get('scene') or 'any scene'}", op.get("scene"), ref or op["npc"])
        partners: list[str] = []
        _find_ops(data, "talk", "npc", partners)
        for npc in sorted(set(partners)):
            if not any(p.id == npc and getattr(catalog.defs.get(p.ref), "dialogues", None) for x in c.scenes for p in _placed(x, maps)):
                sink.add("error", "npc_state_target_missing",
                         f"'{ref or c.name}' opens a conversation with '{npc}', which is not an NPC who talks", None, ref or npc)
        if ref is None:
            continue                     # the campaign's own narrate ops are checked with their scene
        said: list[str] = []
        _find_ops(data, "narrate", "text_id", said)
        own = bool(data.get("campaign_bound"))    # a library definition: the campaign author may not control it
        for tid in sorted(set(said) - set(c.texts)):
            sink.add("error" if own else "warning", "text_missing",
                     f"'{ref}' narrates missing text '{tid}': the players would see an empty line", None, ref)


PLACEABLE_KINDS = ("world_object", "item", "consumable", "weapon", "gear", "tool", "enemy", "npc", "encounter")


def _placement_checks(p: Placement, m: MapDef | None, catalog: Catalog, sink: _Sink, s: Scene, setting: str) -> None:
    d = catalog.defs.get(p.ref)
    if d is None:
        return                      # ref_missing reported once by the reference pass
    if d.kind not in PLACEABLE_KINDS:   # D03: the same rule as engine._instantiate
        sink.add("error", "placement_kind",
                 f"placement '{p.id}': a {d.kind} ('{d.name}') cannot be placed on a scene", s.id, p.id)
        return
    if isinstance(d, WorldObjectDef):
        if p.state is not None and p.state not in d.states:
            sink.add("error", "state_unknown", f"placement '{p.id}': state '{p.state}' is not declared by {d.id}", s.id, p.id)
        if d.subtype == "container" and d.fill_group and d.fill_count and not p.contents:
            sink.add("warning", "contents_unresolved",
                     f"container '{p.id}' contents are not resolved yet (resolved at publication)", s.id, p.id)
    if p.open_group is not None:
        g = catalog.defs.get(p.open_group)
        if not isinstance(g, GroupDef) or g.purpose != "open":
            sink.add("error", "open_group_invalid", f"placement '{p.id}': '{p.open_group}' is not an open group", s.id, p.id)
    for it in getattr(d, "interactions", []):
        if it.open_group is not None:
            g = catalog.defs.get(it.open_group)
            if isinstance(g, GroupDef) and not catalog.group_members(it.open_group):
                sink.add("error", "empty_pool", f"open group '{it.open_group}' of '{p.id}' has no member", s.id, p.id)
    if m is None or m.grid is None:
        return
    c = _cell(p)
    if c is None:
        sink.add("warning", "placement_without_cell", f"placement '{p.id}' has no cell on a grid scene", s.id, p.id)
        return
    if c[0] >= m.grid.cols or c[1] >= m.grid.rows:
        sink.add("error", "placement_outside_grid", f"placement '{p.id}' is outside the grid", s.id, p.id)
        return
    if m.is_blocked(*c):
        pickup = d.kind in ITEM_KINDS or getattr(d, "portable", False) or d.kind in ("npc", "enemy")
        reachable_side = any(static_free(m, n) for n in neighbours(c, "chebyshev"))
        if pickup or not reachable_side:
            sink.add("error", "placement_in_wall", f"placement '{p.id}' ({d.name}) is inside a wall", s.id, p.id)
        else:
            sink.add("warning", "placement_on_wall",
                     f"object '{p.id}' stands on a blocked cell; it is used from an adjacent free cell", s.id, p.id)


def idle_card(d: Any, catalog: Catalog) -> tuple[str, str] | None:
    """0.3.3 W03/W09/W10: a card that is valid and does nothing at the table, because one field in another section was left
    as the form offers it. A warning (code, message): decoration may be meant, but the author has to know."""
    if isinstance(d, WorldObjectDef) and d.subtype == "trap" and not d.trap:
        return "trap_without_effect", f"trap '{d.name}' has no action: a hero who steps on it suffers nothing"
    if isinstance(d, WorldObjectDef) and d.subtype == "door" and len(d.states) > 1 and not any(d.blocks_movement.values()):
        return "door_never_blocks", f"door '{d.name}' blocks the way in none of its states: heroes walk through it closed"
    if isinstance(d, EnemyDef):
        for r in d.body.abilities:
            a = catalog.defs.get(r)
            if not isinstance(a, AbilityDef) or a.passive:
                continue                # a passive one works by itself; a missing one is reported as such
            # enemy_ai: what strikes the heroes is chosen by the weight «ability», what helps the enemies by «support»
            if not d.behaviour.weights.get("ability" if a.attack is not None or a.target == "enemy" else "support"):
                return "enemy_ability_never_used", (f"enemy '{d.name}' never uses '{a.name}': the behaviour gives that "
                                                    "kind of action no weight")
    if isinstance(d, QuestDef) and d.objective.type == "use_item":
        item = catalog.defs.get(d.objective.target or "")
        # B5.4: such a thing is refused while there is nothing to heal or to lift (effects.idle), and the task waits
        if isinstance(item, ConsumableDef) and item.ops and all(_only_mends(op, catalog) for op in item.ops):
            return "quest_item_refused_when_whole", (f"quest '{d.name}' asks to use '{item.name}', which only heals or cleanses: "
                                                     "the game refuses it while nobody needs it")
    return None


def _only_mends(op: Any, catalog: Catalog) -> bool:
    """An op that the engine may find useless at the moment, the same way as ``effects.idle`` reads it."""
    if op.op == "heal":
        return True
    e = catalog.defs.get(op.effect) if op.op == "apply_effect" else None
    return isinstance(e, EffectDef) and e.effect.mode == "instant" and not e.effect.damage and bool(e.effect.heal or e.effect.cleanses)


def _spawn_fit_checks(s: Scene, m: MapDef, eff: list, catalog: Catalog, rs: rules_mod.Ruleset, max_heroes: int,
                      sink: _Sink) -> None:
    """An encounter that a scene's own objects, people or triggers call up must fit the scene's world-spawn limit
    for the largest party: otherwise the engine refuses the whole op list — the text announces a fight that never
    comes, and the flags set with it are lost (audit C-STO-03)."""
    cap = max(2, int(m.free_cells() // rs.capacity.cells_per_enemy))
    sources: list[tuple[str, Any]] = [(t.id, [op.model_dump(mode="json") for op in t.ops]) for t in s.triggers]
    seen: set[str] = set()
    for p in eff:
        d = catalog.defs.get(p.ref)
        refs = [p.ref] + (list(d.dialogues) if isinstance(d, NpcDef) else [])
        for r in refs:
            if r not in seen and r in catalog.defs:
                seen.add(r)
                sources.append((r, catalog.defs[r].model_dump(mode="json")))
    for ref, data in sources:
        encs: list[str] = []
        _find_ops(data, "spawn_encounter", "encounter", encs)
        for e in sorted(set(encs)):
            enc = catalog.defs.get(e)
            members = getattr(enc, "members_for", None)
            if members is None:
                continue
            total = sum(x.count for x in members(max_heroes))
            if total > cap:
                sink.add("error", "encounter_too_big_for_scene",
                         f"'{ref}' calls up '{e}': {total} characters for a party of {max_heroes}, but the scene "
                         f"allows {cap} — the engine would refuse it and the fight would never start", s.id, ref)
        spars: list[dict[str, Any]] = []
        _find_op_dicts(data, "spar", spars)
        for o in spars:
            op = OpSpar.model_validate(o)
            why = next((w for n in range(1, max_heroes + 1) if (w := sparring.misfit(catalog.defs, op, n))), None)
            if why is not None:
                sink.add("error", "spar_cannot_be_held",
                         f"'{ref}' calls a training fight that cannot be held ({why}): it needs one trainer for any party "
                         f"and a real training weapon — the engine would refuse the whole answer", s.id, ref)


def _blocking_cells(s: Scene, m: MapDef, catalog: Catalog) -> set[Cell]:
    """Cells the scene's own placements block for good: world objects that block in every one of their states
    (a door opens, broken stairs get mended — those do not count), and npcs (they stay on their cell; an enemy
    does not count — it moves, falls or flees)."""
    out: set[Cell] = set()
    for p in effective_placements(s, m):
        c = _cell(p)
        d = catalog.defs.get(p.ref)
        if c is None or d is None:
            continue
        if isinstance(d, WorldObjectDef):
            if all(d.blocks_movement.get(st, False) for st in d.states):
                out.add(c)
        elif d.kind == "npc":
            out.add(c)
    return out


def _gather_cells(s: Scene, m: MapDef, catalog: Catalog, point: Cell, adj: str) -> int:
    """How many heroes can stand at a map point at once: the point and its legal one-step neighbours (the engine's
    grid.at_point rule: no diagonal across a wall corner), minus walls and what the scene places there."""
    from app.game import grid
    sp = grid.Space(cols=m.grid.cols, rows=m.grid.rows, mask=m.blocked, adjacency=adj)  # type: ignore[union-attr]
    blocked = _blocking_cells(s, m, catalog)
    return sum(1 for c in sp.cells_within(point, 1)
               if sp.static_free(c) and c not in blocked and grid.at_point(sp, c, point))


def _area_checks(area, m: MapDef | None, sink: _Sink, sid: str, ref: str) -> None:
    if not area or m is None or m.grid is None:
        return
    cells = [c for r in area for c in r.cells()]
    if not any(static_free(m, c) for c in cells):
        sink.add("error", "area_in_wall", f"'{ref}': its area covers only blocked cells", sid, ref)


def _obtainable_items(c: Campaign, maps: dict[str, MapDef], found: set[str], catalog: Catalog) -> set[str]:
    """Every item a hero of this campaign can ever come to hold: gifts (give_item, also from groups), pick-ups and
    container contents on its scenes (with fill groups), the lobby's starting kits."""
    out = _unplaced_items(c, found, catalog, objects=True)

    def members(gid: str | None) -> list[str]:
        return catalog.group_members(gid) if gid and isinstance(catalog.defs.get(gid), GroupDef) else []

    for s in c.scenes:
        for p in effective_placements(s, maps.get(map_key(s.map_id, s.map_version))):
            d = catalog.defs.get(p.ref)
            if d is None:
                continue
            if d.kind in ITEM_KINDS or getattr(d, "portable", False):
                out.add(p.ref)
            out.update(p.contents)
            if isinstance(d, WorldObjectDef) and d.fill_group:
                out.update(members(d.fill_group))
    return out


def _unplaced_items(c: Campaign, found: set[str], catalog: Catalog, *, objects: bool) -> set[str]:
    """The part of ``_obtainable_items`` that does not lie on a map: gifts of triggers, answers, quests, events and
    items, the lobby's starting kits. ``objects``: also what the actions of world objects give (``_accessible_items``
    judges those object by object). An enemy's ``loot_group`` and an encounter's ``reward_group`` are not gifts: the
    engine never reads them (W15), so a key that lies only there is a key nobody ever gets."""
    out: set[str] = set()

    def members(gid: str | None) -> list[str]:
        return catalog.group_members(gid) if gid and isinstance(catalog.defs.get(gid), GroupDef) else []

    sources: list[Any] = [c.model_dump(mode="json")]
    for r in sorted(found):
        d = catalog.defs.get(r)
        if d is not None:
            sources.append(d.model_dump(mode="json", exclude=None if objects or not isinstance(d, WorldObjectDef)
                                        else {"interactions"}))
    for data in sources:
        items: list[str] = []
        groups: list[str] = []
        _find_ops(data, "give_item", "item", items)
        _find_ops(data, "give_item", "group", groups)
        out.update(items)
        for g in groups:
            out.update(members(g))
    classes, templates = party_defs(c, catalog)
    for r in [*classes, *templates]:
        d = catalog.defs.get(r)
        out.update(getattr(d, "starting_items", []) or [])
        out.update(getattr(d, "items", []) or [])
        out.update(getattr(d, "equipped", []) or [])
    return out


def _idle_gifts(found: set[str], catalog: Catalog) -> set[str]:
    """What lies in the ``loot_group`` of an enemy or the ``reward_group`` of an encounter: a promise nobody keeps (W15)."""
    groups = {getattr(catalog.defs.get(r), k, None) for r in found for k in ("loot_group", "reward_group")}
    return {i for g in groups if g and isinstance(catalog.defs.get(g), GroupDef) for i in catalog.group_members(g)}


@dataclass
class _Access:
    """What the heroes can come to hold and where they can walk (E2), see ``_accessible_items``."""
    items: set[str]
    heroes: dict[str, set[Cell]]            # scene -> cells they can walk to from some point of its map
    solid: dict[str, set[Cell]]             # scene -> cells of objects nobody can ever get out of the way
    shut: list[tuple[str, str]]             # (scene, placement): a container nobody can ever open or empty


def _placed_group(p: Any, d: WorldObjectDef, it: Any) -> str | None:
    """engine._group_for: the placement override of unlock/open groups."""
    if getattr(p, "open_group", None) and it.action in ("unlock", "open"):
        if it.open_group is not None or not any(x.open_group for x in d.interactions):
            return p.open_group
    return it.open_group


def _accessible_items(c: Campaign, maps: dict[str, MapDef], found: set[str], catalog: Catalog, adj: str) -> _Access:
    """E2: what the heroes can come to hold, judged in order. A chest gives its contents only when a chain of
    actions somebody can perform with what is already obtainable opens it, an action gives its gifts only when it can
    be performed, and both only next to a cell the party can walk to from some point of the map. Grown until stable,
    so two chests holding each other's key give nothing. What cannot be judged here (checks, stats, flags, quests,
    in which order the scenes come) counts as possible: «not obtainable» is a proof, never a guess."""
    from app.game import reach
    items = _unplaced_items(c, found, catalog, objects=False)
    placed: list[tuple[Any, MapDef | None, list[Any]]] = []
    for s in c.scenes:
        m = maps.get(map_key(s.map_id, s.map_version))
        placed.append((s, m, [(p, catalog.defs[p.ref]) for p in effective_placements(s, m) if p.ref in catalog.defs]))

    def can(p: Any, d: WorldObjectDef):
        return lambda it: reach.interaction_possible(it, items, catalog, _placed_group(p, d, it))

    while True:
        before = len(items)
        heroes: dict[str, set[Cell]] = {}
        solid: dict[str, set[Cell]] = {}
        shut: list[tuple[str, str]] = []
        for s, m, eff in placed:
            cells: set[Cell] | None = None              # None = no geometry to judge: everything is next to the party
            if m is not None and m.grid is not None:
                solid[s.id] = {(p.cell.x, p.cell.y) for p, d in eff if p.cell is not None
                               and isinstance(d, WorldObjectDef) and not reach.may_stop_blocking(d, p.state, can(p, d))}
                starts = [(pt.cell.x, pt.cell.y) for pt in m.points if pt.cell is not None]
                cells = heroes[s.id] = reach.flood(m.grid.cols, m.grid.rows, m.blocked, adj, starts,
                                                   solid[s.id].__contains__)
            for p, d in eff:
                cell = (p.cell.x, p.cell.y) if p.cell is not None else None
                if cells and cell is not None and cell not in cells and not any(n in cells for n in neighbours(cell, adj)):
                    continue
                if d.kind in ITEM_KINDS or getattr(d, "portable", False):
                    items.add(p.ref)
                if not isinstance(d, WorldObjectDef):
                    continue
                states, doable = reach.outlook(d, p.state, can(p, d))
                inside = set(p.contents)
                if d.fill_group and isinstance(catalog.defs.get(d.fill_group), GroupDef):
                    inside |= set(catalog.group_members(d.fill_group))
                if inside:
                    if reach.contents_open(d, False, states, doable):
                        items |= inside
                    else:
                        shut.append((s.id, p.id))
                for i in doable:
                    items |= reach.gifts(catalog, d.interactions[i].ops)
        if len(items) == before:
            return _Access(items, heroes, solid, shut)


def _removal_checks(c: Campaign, maps: dict[str, MapDef], found: set[str], catalog: Catalog, sink: _Sink) -> None:
    """F03: a ``remove_item`` (hand over) of something the campaign never lets a hero hold can never be offered. An
    item that only an idle loot or reward group names is told as a warning: an older story that passed the check with
    it can still be published, and whether its ending is lost the search for dead ends decides by itself."""
    sources: list[tuple[str | None, Any]] = [(None, c.model_dump(mode="json"))]
    sources += [(r, catalog.defs[r].model_dump(mode="json")) for r in sorted(found) if r in catalog.defs]
    wanted = [(ref, item) for ref, data in sources for item in _found_items(data, "remove_item")]
    if not wanted:
        return
    have = _obtainable_items(c, maps, found, catalog)
    idle = _idle_gifts(found, catalog)
    for ref, item in sorted(set(wanted), key=lambda x: (x[0] or "", x[1])):
        d = catalog.defs.get(item)
        if d is None or item in have:
            continue
        sink.add("warning" if item in idle else "error", "remove_item_never_obtainable",
                 f"'{ref or c.name}' takes '{d.name}' ({item}) from a hero, but nothing in the campaign ever gives "
                 "it: the answer or action can never be offered", None, ref or item)


def _found_items(data: Any, op: str) -> list[str]:
    out: list[str] = []
    _find_ops(data, op, "item", out)
    return out


def _sets(ops) -> set[str]:
    return {op.flag for op in ops if op.op in FLAG_OPS and op.value}


def _ending_exclusivity(c: Campaign, maps: dict[str, MapDef], catalog: Catalog, sink: _Sink) -> None:
    """F02: one playthrough reaches one resolution. An ENDING FLAG is the flag a required quest waits for, or one a
    transition into a terminal scene needs (also through the quest it names). Every CHOICE that can set it — a
    dialogue answer or an object action on the campaign's scenes, or (one level up) the choices that start the quest
    / set the flag a trigger setting it waits for — must be closed by each other such choice: its condition's
    ``flag_absent`` names a flag the other choice sets (or both are actions of one object whose states exclude each
    other) — unless taking it afterwards changes nothing more (same flags, no quest, no fight). Otherwise, after one
    resolution the others stay open and a second ending fires in the same run."""
    if c.kind != "story":
        return
    terminal = {s.id for s in c.scenes if s.role == "terminal" or s.outcome is not None}
    quests = {b.quest: catalog.defs.get(b.quest) for b in c.quests}
    ending: set[str] = set()
    named: set[str] = set()
    for qid, d in quests.items():
        if isinstance(d, QuestDef) and not d.optional:
            named.add(qid)
    for t in c.transitions:
        if t.to_scene in terminal or (t.two_way and t.from_scene in terminal):
            if t.condition.flag:
                ending.add(t.condition.flag)
            if t.condition.quest_done:
                named.add(t.condition.quest_done)
    for qid in named:
        d = quests.get(qid) or catalog.defs.get(qid)
        if isinstance(d, QuestDef) and d.objective.type == "flag" and d.objective.flag:
            ending.add(d.objective.flag)
    if not ending:
        return
    # choices: (label, condition, ops, object key, interaction) on the campaign's scenes
    choices: list[tuple[str, Condition, list, tuple | None, Any]] = []
    seen_dlg: set[str] = set()
    triggers: list[tuple[str, Any]] = []
    for s in c.scenes:
        for p in effective_placements(s, maps.get(map_key(s.map_id, s.map_version))):
            d = catalog.defs.get(p.ref)
            if isinstance(d, WorldObjectDef):
                for i, it in enumerate(d.interactions):
                    choices.append((f"{p.id}:{it.action}", it.condition, list(it.ops), (s.id, p.id), it))
            elif isinstance(d, NpcDef):
                for dl in d.dialogues:
                    dd = catalog.defs.get(dl)
                    if not isinstance(dd, DialogueDef) or dl in seen_dlg:
                        continue
                    seen_dlg.add(dl)
                    for n in live_nodes(dd):
                        for o in n.options:
                            choices.append((f"{dl}:{o.id}", o.condition, list(o.ops), None, None))
                            if o.fail_ops:
                                choices.append((f"{dl}:{o.id}:fail", o.condition, list(o.fail_ops), None, None))
        for t in s.triggers:
            triggers.append((f"{s.id}:{t.id}", t))

    def setting(flag: str) -> list[tuple[str, Condition, list, tuple | None, Any]]:
        out = [ch for ch in choices if flag in _sets(ch[2])]
        for _, t in triggers:
            if flag not in _sets(t.ops):
                continue
            if t.condition.quest_done:        # the choices that start the quest whose completion fires it
                out += [ch for ch in choices if any(op.op == "start_quest" and op.quest == t.condition.quest_done
                                                    for op in ch[2])]
            elif t.source == "flag" and t.condition.flag:
                out += [ch for ch in choices if t.condition.flag in _sets(ch[2])]
        uniq: dict[str, tuple] = {}
        for ch in out:
            uniq.setdefault(ch[0], ch)
        return list(uniq.values())

    def closed_by(a, b) -> bool:
        """Choice ``a`` is no longer open once ``b`` was taken."""
        if _sets(b[2]).intersection([a[1].flag_absent, *a[1].flags_none]):
            return True
        if a[3] is not None and a[3] == b[3]:
            ia, ib = a[4], b[4]
            if ia.from_states and ib.to_state and ib.to_state not in ia.from_states:
                return True
        return False

    def outcome(ch) -> set:
        return ({("f", f) for f in _sets(ch[2])} | {("q", op.quest) for op in ch[2] if op.op == "start_quest"}
                | {("e", op.encounter) for op in ch[2] if op.op == "spawn_encounter"})

    def adds(a, b) -> bool:
        """Taking ``a`` after ``b`` changes the story again (another ending flag, quest or fight) — two ways to learn
        the same thing that set the same flags are harmless."""
        return bool(outcome(a) - outcome(b))

    for flag in sorted(ending):
        srcs = setting(flag)
        if len(srcs) < 2:
            continue
        open_after = sorted({a[0] for a in srcs for b in srcs if a[0] != b[0] and not closed_by(a, b) and adds(a, b)})
        if open_after:
            sink.add("warning", "ending_choices_not_exclusive",
                     f"the ending flag '{flag}' is set by choices that do not exclude each other "
                     f"({', '.join(open_after)}): after one resolution the others stay open and a second ending can "
                     "fire in the same playthrough — give each a flag_absent of a flag every other one sets",
                     None, flag)


def _cond_refs(cond: Condition, catalog: Catalog, sink: _Sink, sid: str | None, ref: str) -> None:
    for g in (cond.has_item_in_group,):
        if g and isinstance(catalog.defs.get(g), GroupDef) and not catalog.group_members(g):
            sink.add("error", "empty_pool", f"'{ref}': condition group '{g}' has no member", sid, ref)


def _ops_checks(ops, catalog: Catalog, sink: _Sink, sid: str | None, ref: str, text_ids: set[str]) -> None:
    for op in ops:
        if op.op == "narrate" and op.text_id not in text_ids:
            sink.add("error", "text_missing", f"'{ref}' narrates missing text '{op.text_id}'", sid, ref)
        if op.op == "give_item":
            if op.item is None and op.group is None:
                sink.add("error", "give_item_empty", f"'{ref}' gives an item without item or group", sid, ref)
            if op.group and isinstance(catalog.defs.get(op.group), GroupDef) and not catalog.group_members(op.group):
                sink.add("error", "empty_pool", f"'{ref}' gives from empty group '{op.group}'", sid, ref)


def _pool_checks(pool, catalog: Catalog, sink: _Sink, sid: str | None, setting: str) -> None:
    from app.game.fill import pool_candidates
    events = list(pool.events)
    for e in pool.events:
        d = catalog.defs.get(e)
        if d is not None and not isinstance(d, EventDef):
            sink.add("error", "event_kind", f"event pool '{pool.id}': '{e}' is not an event", sid, e)
        elif d is not None and not compatible_setting(d.setting, setting):
            sink.add("warning", "setting_mismatch", f"event '{d.name}' ({d.setting}) in a {setting} campaign", sid, e)
    if pool.groups:
        cands, notes = pool_candidates(catalog, pool.groups, setting)
        for n in notes:
            sink.add("warning", "candidate_rejected", n, sid, pool.id)
        events += cands
    if not events:
        sink.add("error", "empty_pool", f"event pool '{pool.id}' has no usable event", sid, pool.id)


# ------------------------------------------------------------------------------ geometric search

@dataclass
class _Obj:
    sid: str
    pid: str
    ref: str
    d: Any
    cell: Cell | None
    state0: str
    open_group: str | None
    contents: tuple[str, ...]
    unresolved: tuple[str, ...]       # candidate members when contents are not resolved yet
    hidden: bool
    pickup: bool
    container: bool
    relevant: bool = True             # can change reachability/gains (a hidden decoration/trap that blocks nothing is not)
    keyed: bool = False               # some interaction needs an open group
    # hidden placements (spec-validate#4): "visible" (a hero bumps into it), "never" (nothing can reveal it),
    # "flag" (only reveal_area ops the search models: revealed once one of ``reveal_flags`` is set),
    # "unknown" (a random event, an item/ability, a quest reward, trap detection or a character's own move)
    reveal: str = "unknown"
    reveal_flags: tuple[str, ...] = ()


GATES = ("open", "search", "take")    # interactions that hand out container contents


@dataclass
class _SceneM:
    s: Scene
    m: MapDef | None
    grid: bool
    objs: list[_Obj]
    terminal: bool


@dataclass(frozen=True)
class _St:
    pos: tuple
    inv: tuple
    objst: frozenset
    taken: frozenset
    flags: frozenset
    qa: frozenset
    qd: frozenset


class _W:
    def __init__(self, st: _St):
        self.pos = st.pos
        self.inv: dict[str, int] = dict(st.inv)
        self.objst: dict[tuple, str] = {(a, b): c for a, b, c in st.objst}
        self.taken: set = set(st.taken)
        self.flags: set = set(st.flags)
        self.qa: set = set(st.qa)
        self.qd: set = set(st.qd)

    def freeze(self, pos: tuple | None = None) -> _St:
        return _St(pos or self.pos, tuple(sorted((k, v) for k, v in self.inv.items() if v > 0)),
                   frozenset((a, b, c) for (a, b), c in self.objst.items()), frozenset(self.taken),
                   frozenset(self.flags), frozenset(self.qa), frozenset(self.qd))


def _stat_floor(c: Campaign, catalog: Catalog, rs: rules_mod.Ruleset) -> dict[str, int]:
    """The lowest starting value of each characteristic among the heroes the lobby accepts for this campaign
    (every allowed class with the lowest legal base; a class penalty is paid from the base, D13)."""
    classes, _ = party_defs(c, catalog)
    base_min = rs.stats.base_min
    floor: dict[str, int] = {}
    mods = [dict(getattr(catalog.defs.get(cl), "stat_mods", {}) or {}) for cl in classes] or [{}]
    for st in ("strength", "dexterity", "endurance", "intellect", "perception", "luck"):
        floor[st] = min(max(base_min + int(m.get(st, 0)), 0) for m in mods)
    return floor


class _Model:
    def __init__(self, c: Campaign, maps: dict[str, MapDef], catalog: Catalog, rs: rules_mod.Ruleset, opt: bool,
                 *, prefer_keys: bool = False, checks_allowed_on: Iterable[tuple[str, str]] = (),
                 stats_pessimistic: bool = False, checks: str = "pass"):
        self.c, self.cat, self.rs, self.opt = c, catalog, rs, opt
        # audit-2 P4: how a risky check ends. "pass" — as the party wants; "fail" — always badly (a party may fail each
        # one-try check for good); "none" — nothing that needs a check is counted on, whichever way it ends; "either" —
        # both ends are followed and neither can be counted on (W23)
        self.checks = checks
        self.alone = c.party.max_heroes == 1        # one hero, one try: a check that failed cannot succeed for a friend
        # audit-2 P4: a stat requirement is decided against the party the campaign allows. Every allowed hero has
        # at least stat_floor[s] at the start (custom heroes are always allowed: base_min, the class modifier,
        # never below 0); a requirement at or below it is always met. stats_pessimistic: any higher requirement
        # is NOT met (a legal party may lack such a hero) — the other undecided facts keep self.opt.
        self.stats_pessimistic = stats_pessimistic
        self.stat_floor = _stat_floor(c, catalog, rs)
        self.stat_needs: set[str] = set()
        # prefer_keys (reservation): a check interaction (force, pick lock) does not count on an object that has a
        # keyed route, so the key is reserved; ``checks_allowed_on`` lists objects whose key cannot be placed.
        self.prefer_keys = prefer_keys
        self.checks_allowed_on = set(checks_allowed_on)
        self.routes: dict[tuple[str, str], set[str]] = {}
        self.adj = adjacency(rs)
        self.unknown: set[str] = set()
        self._groups: dict[str, list[str]] = {}
        self._live_actions = {
            d.id: [(n.id, o) for n in live_nodes(d) for o in n.options if o.ops or (o.check and o.fail_ops)]
            for d in self.cat.defs.values() if isinstance(d, DialogueDef)
        }
        self._lines = {d.id: opening_lines(d) for d in self.cat.defs.values() if isinstance(d, DialogueDef) and d.starts}
        # Map and adjacency are fixed for the lifetime of this search.
        self._regions: dict[tuple[str, Cell, frozenset[Cell]], set[Cell]] = {}
        self.scenes: dict[str, _SceneM] = {}
        for s in c.scenes:
            m = maps.get(map_key(s.map_id, s.map_version))
            objs = []
            for p in effective_placements(s, m):
                d = catalog.defs.get(p.ref)
                if d is None:
                    continue
                state0 = p.state or getattr(d, "initial_state", "default")
                unresolved: tuple[str, ...] = ()
                if isinstance(d, WorldObjectDef) and d.subtype == "container" and not p.contents and d.fill_group and d.fill_count:
                    unresolved = tuple(self.members(d.fill_group))
                o = _Obj(s.id, p.id, p.ref, d, _cell(p), state0, p.open_group, tuple(p.contents), unresolved,
                         p.hidden, d.kind in ITEM_KINDS or bool(getattr(d, "portable", False)),
                         isinstance(d, WorldObjectDef) and d.subtype == "container")
                o.relevant = self._relevant(o)
                o.keyed = isinstance(d, WorldObjectDef) and any(self.group_of(o, it) for it in d.interactions)
                objs.append(o)
            self.scenes[s.id] = _SceneM(s, m, m is not None and m.grid is not None, objs,
                                        s.role == "terminal" or s.outcome is not None)
        self.points: dict[tuple[str, str], Cell | None] = {}
        for sid, sm in self.scenes.items():
            for p in (sm.m.points if sm.m else []):
                self.points[(sid, p.id)] = _cell(p) if sm.grid else NOGRID
        self.quests: dict[str, tuple[Any, QuestDef]] = {}
        for b in c.quests:
            d = catalog.defs.get(b.quest)
            if isinstance(d, QuestDef):
                self.quests[b.quest] = (b, d)
        # negative readers
        self.neg_flags: set[str] = set()
        self.neg_quests: set[str] = set()
        for cond in self._all_conditions():
            if cond.quest_active:
                self.neg_quests.add(cond.quest_active)
        self.relevant_flags: set[str] = set()
        self.neg_flags = self._negative_flags()
        self.wanted = self._wanted_items()
        self.off, self.mute = self._gone_on_entry(maps)
        self.count_cap = {q: cap for q in self.quests for cap in [self._count_limit(q)] if cap is not None}
        self.reveal_used: set[str] = set()
        # F03: hand-over choices (remove_item) met by their condition somewhere / also carrying what they take
        self.rm_cond: set[str] = set()
        self.rm_ok: set[str] = set()
        self._classify_hidden()

    def _wanted_items(self) -> set[str]:
        """Items something in the campaign asks for: a check that gives only other things changes no route."""
        out: set[str] = set()
        for cond in self._all_conditions():
            out |= {cond.has_item} if cond.has_item else set()
            out |= set(self.members(cond.has_item_in_group)) if cond.has_item_in_group else set()
        for sm in self.scenes.values():
            for o in sm.objs:
                for it in getattr(o.d, "interactions", []):
                    for g in (self.group_of(o, it), it.check.tool_group if it.check else None):
                        out |= set(self.members(g)) if g else set()
        for _, q in self.quests.values():
            out |= ({q.objective.target} if q.objective.target else set()) | set(self.members(q.objective.group or ""))
        out |= {op.item for _, ops, _ in self._sources() for op in ops if op.op == "remove_item"}
        return out

    def matters(self, ops) -> bool:
        """Can these ops change where the party gets to?"""
        return any(op.op in ("start_quest", "spawn_encounter", "reveal_area", "remove_item")
                   or (op.op in FLAG_OPS and (not op.value or op.flag in self.relevant_flags or op.flag in self.neg_flags))
                   or (op.op == "give_item" and bool(({op.item} if op.item else set(self.members(op.group or ""))) & self.wanted))
                   for op in ops)

    # -- characters who are never met ------------------------------------------------------
    def _gone_on_entry(self, maps: dict[str, MapDef]) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
        """A09: characters an op ``npc_state`` takes away before anybody can speak to them: (not on the map, no talk).
        Counted only when it is certain: the op runs without a condition on entering the character's own scene or the
        first scene of the story, in a trigger that cannot be refused, and nothing in the campaign ever brings the
        character back. Every other removal leaves a time to talk and is not held against the author."""
        sure = {"npc_state", "set_flag", "narrate", "atmosphere", "start_quest", "give_item"}
        people = {(sid, o.pid) for sid, sm in self.scenes.items() for o in sm.objs if isinstance(o.d, NpcDef)}

        def meant(scene: str | None, npc: str, here: str | None) -> set[tuple[str, str]]:      # engine Tx.npc_scenes
            if scene is not None or (here, npc) in people:
                return {(scene or here, npc)} & people                                         # type: ignore[arg-type]
            return {p for p in people if p[1] == npc}

        leaves: dict[tuple[str, str], str] = {}
        for sid, sm in self.scenes.items():
            for t in sorted(sm.s.triggers, key=lambda t: (t.order, t.id)):
                if t.source != "scene_enter" or t.condition != Condition() or any(op.op not in sure for op in t.ops):
                    continue
                for op in t.ops:
                    if op.op == "npc_state":
                        for p in meant(op.scene, op.npc, sid):
                            if p[0] == sid or sid == self.c.start_scene:
                                leaves[p] = op.state
        if not any(st != "active" for st in leaves.values()):
            return set(), set()
        every: list[dict[str, Any]] = []
        _find_op_dicts(self.c.model_dump(mode="json"), "npc_state", every)
        for r in sorted(referenced_defs(self.c, maps, self.cat)[0]):
            _find_op_dicts(self.cat.defs[r].model_dump(mode="json"), "npc_state", every)

        def later(p: tuple[str, str], state: str) -> bool:
            return any(op["npc"] == p[1] and op.get("scene") in (None, p[0]) and op["state"] == state for op in every)
        mute = {p for p, st in leaves.items() if st != "active" and not later(p, "active")}
        return {p for p in mute if leaves[p] == "gone" and not later(p, "silent")}, mute

    def gifts(self, o: _Obj) -> list[Any]:
        """What a character's answers can give or set (the ops that count for the story)."""
        return [op for dl in getattr(o.d, "dialogues", []) for _, x in self._live_actions.get(dl, [])
                for op in [*x.ops, *x.fail_ops] if op.op in ("give_item", "start_quest")
                or (op.op in FLAG_OPS and op.flag in self.relevant_flags)]

    # -- how far a goal can be counted -----------------------------------------------------
    def _count_limit(self, qid: str) -> int | None:
        """A14: the most a goal can ever count when the engine counts each thing once (``quests.progress`` keys: a place,
        an object, an answer), if that is less than the goal asks for; None = no such limit."""
        ob = self.quests[qid][1].objective
        played = [sm for sm in self.scenes.values() if sm.s.outcome is None]        # nobody acts on a scene that ends the story
        if ob.count <= 1 or ob.type not in ("visit", "interact", "dialogue"):
            return None
        if ob.type == "visit":
            n = 1 if ob.area is None else (ob.area in self.scenes) + sum(
                any(r.id == ob.area for r in (sm.m.regions if sm.m else [])) for sm in played)
        elif ob.type == "interact":
            targets = set(self.members(ob.group or "")) | {ob.target}
            n = sum(1 for sm in played for o in sm.objs if isinstance(o.d, WorldObjectDef) and (o.ref in targets or o.pid in targets))
        else:
            dd = self.cat.defs.get(ob.target or "")
            n = 1 if ob.flag else len({o.id for x in live_nodes(dd) for o in x.options}) if isinstance(dd, DialogueDef) else 0
        return n if 1 <= n < ob.count else None              # nothing at all to count: «cannot be reached» says it

    # -- hidden placements -----------------------------------------------------------------
    def _classify_hidden(self) -> None:
        """Engine rules for an author-hidden placement: it cannot be taken or used until a ``reveal_area`` op covers
        its cell (``Tx.reveal_area`` acts on the CURRENT scene's map) or a hero bumps into it while it blocks
        movement. Ops of this scene's triggers, object interactions and NPC dialogues run in this scene and are
        modelled by the search (a flag per revealed area); a reveal from anywhere else (random events, items,
        abilities, quest rewards, a trap) stays undecided. Characters (revealed when they attack or are bumped)
        and traps (passive detection) stay undecided as before."""
        todo = [o for sm in self.scenes.values() for o in sm.objs if o.hidden and o.relevant]
        if not todo:
            return
        foreign: set[str] | None = None
        local: dict[str, tuple[set[str], set[str]]] = {}
        for o in todo:
            d = o.d
            if d.kind in ("npc", "enemy", "encounter") or (isinstance(d, WorldObjectDef) and d.subtype == "trap"):
                continue
            sm = self.scenes[o.sid]
            if isinstance(d, WorldObjectDef) and any(d.blocks_movement.values()):
                if sm.grid and o.cell is not None and self.blocks(o, o.state0):
                    o.reveal = "visible"           # engine._reveal_blocker: walking into it reveals it
                continue
            if not sm.grid or o.cell is None or sm.m is None:
                o.reveal = "never"                 # reveal_area only uncovers objects standing on a cell
                continue
            areas = {r.id for r in sm.m.regions if any(o.cell in rect.cells() for rect in r.rects)}
            if o.sid not in local:
                local[o.sid] = self._scene_reveals(sm)
            mine, unsure = local[o.sid]
            if areas & unsure:
                continue
            if foreign is None:
                foreign = self._foreign_reveals()
            if areas & foreign:
                continue
            hit = sorted(areas & mine)
            if hit:
                o.reveal = "flag"
                o.reveal_flags = tuple(f"@rv:{o.sid}:{a}" for a in hit)
                self.reveal_used.update(o.reveal_flags)
            else:
                o.reveal = "never"

    def _scene_reveals(self, sm: "_SceneM") -> tuple[set[str], set[str]]:
        """Areas revealed by the ops of one scene the search applies (triggers, interactions, live dialogue options)
        and areas revealed by ops it does not apply (the scene's traps and event pool)."""
        def areas(ops) -> set[str]:
            return {op.area for op in ops if getattr(op, "op", None) == "reveal_area"}
        mine: set[str] = set()
        unsure: set[str] = set()
        for t in sm.s.triggers:
            mine |= areas(t.ops)
        for o in sm.objs:
            for it in getattr(o.d, "interactions", []) or []:
                mine |= areas(it.ops)
            unsure |= areas(getattr(o.d, "trap", []) or [])
            if isinstance(o.d, NpcDef):
                for dl in o.d.dialogues:
                    dd = self.cat.defs.get(dl)
                    if isinstance(dd, DialogueDef):
                        for n in live_nodes(dd):
                            for op in n.options:
                                mine |= areas(op.ops)
        return mine, unsure

    def _foreign_reveals(self) -> set[str]:
        """Area ids of every reveal_area op that may run in any scene: events, items, abilities, quest rewards…
        (every definition except world objects and dialogues, whose ops run where they are placed)."""
        out: set[str] = set()

        def walk(x: Any) -> None:
            if isinstance(x, dict):
                if x.get("op") == "reveal_area" and isinstance(x.get("area"), str):
                    out.add(x["area"])
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        for d in self.cat.defs.values():
            if isinstance(d, (WorldObjectDef, DialogueDef)):
                continue
            raw = d.model_dump_json()
            if '"reveal_area"' in raw:
                walk(d.model_dump(mode="json"))
        return out

    def revealed(self, o: _Obj, w: "_W | None") -> bool:
        if o.reveal == "visible":
            return True
        if o.reveal == "never":
            return False
        if o.reveal == "flag" and w is not None:
            return any(f in w.flags for f in o.reveal_flags)
        return self.unk("hidden placement")

    def _all_conditions(self) -> Iterable[Condition]:
        for t in self.c.transitions:
            yield t.condition
        for sm in self.scenes.values():
            for t in sm.s.triggers:
                yield t.condition
            for o in sm.objs:
                for it in getattr(o.d, "interactions", []):
                    yield it.condition
                if isinstance(o.d, NpcDef):
                    for dl in o.d.dialogues:
                        dd = self.cat.defs.get(dl)
                        if isinstance(dd, DialogueDef):
                            for n in live_nodes(dd):
                                for op in n.options:
                                    yield op.condition

    def _sources(self) -> list[tuple[Condition, list, str | None]]:
        """(condition, ops, to_state key) of everything on the campaign's scenes that runs ops: triggers, object
        actions, NPC answers (with their fail ops), quest rewards; transitions as ops-less readers."""
        out: list[tuple[Condition, list, str | None]] = [(t.condition, [], "@transition") for t in self.c.transitions]
        for sm in self.scenes.values():
            out += [(t.condition, list(t.ops), None) for t in sm.s.triggers]
            for o in sm.objs:
                its = getattr(o.d, "interactions", [])
                for it in its:
                    # a state change matters when it can open the way, the contents or another action of the object
                    opens = it.to_state is not None and (
                        any(getattr(o.d, "blocks_movement", {}).values()) or o.container
                        or any(it.to_state in x.from_states for x in its))
                    out.append((it.condition, list(it.ops), f"{o.sid}:{o.pid}:{it.to_state}" if opens else None))
                if isinstance(o.d, NpcDef):
                    for dl in o.d.dialogues:
                        dd = self.cat.defs.get(dl)
                        if isinstance(dd, DialogueDef):
                            for n in live_nodes(dd):
                                for op in n.options:
                                    out.append((op.condition, list(op.ops), None))
                                    if op.fail_ops:
                                        out.append((op.condition, list(op.fail_ops), None))
        out += [(Condition(), list(q.rewards), None) for _, q in self.quests.values()]
        return out

    def _negative_flags(self) -> set[str]:
        """Flags whose setting can CLOSE something worth having (a ``flag_absent`` reader): the search branches on
        the ops that set them. A reader whose gains every setter of its flag already gives is redundant — closing it
        loses nothing (e.g. a second way to befriend the same spirit, or a hand-over that only spends an item) — so
        it does not make the flag negative (fewer branches, same reachability). Gains count only RELEVANT flags:
        those a transition, a quest objective or (transitively) something with a real gain reads; a flag read only
        by a narration trigger changes no route."""
        srcs = self._sources()
        relevant: set[str] = {f for t in self.c.transitions for f in (
            t.condition.flag, t.condition.flag_absent, *t.condition.flags_all, *t.condition.flags_none) if f}
        relevant |= {q.objective.flag for _, q in self.quests.values() if q.objective.flag}

        def hard(cond_ops) -> bool:
            _, ops, state = cond_ops
            return bool(state) or any(op.op in ("give_item", "start_quest", "spawn_encounter", "reveal_area")
                                      or (op.op in FLAG_OPS and (not op.value or op.flag in relevant)) for op in ops)
        grew = True
        while grew:
            grew = False
            for src in srcs:
                if hard(src):
                    for f in (src[0].flag, src[0].flag_absent, *src[0].flags_all, *src[0].flags_none):
                        if f and f not in relevant:
                            relevant.add(f)
                            grew = True
        self.relevant_flags = relevant

        def gains(src) -> set | None:
            cond, ops, state = src
            if state == "@transition" or any(op.op in FLAG_OPS and not op.value for op in ops):
                return None                       # never redundant
            g: set = {("s", state)} if state else set()
            for op in ops:
                if op.op in FLAG_OPS and op.flag in relevant:
                    g.add(("f", op.flag))
                elif op.op == "give_item":
                    g.add(("i", op.item or op.group, op.count))
                elif op.op == "start_quest":
                    g.add(("q", op.quest))
                elif op.op == "spawn_encounter":
                    g.add(("e", op.encounter))
                elif op.op == "reveal_area":
                    g.add(("a", op.area))
            return g

        neg: set[str] = set()
        for src in srcs:
            neg.update(src[0].flags_none)
            f = src[0].flag_absent
            if not f or f in neg:
                continue
            mine = gains(src)
            setters = [x for x in srcs if any(op.op in FLAG_OPS and op.value and op.flag == f for op in x[1])]
            if mine is None or any(not mine <= (gains(x) or set()) for x in setters) or not setters:
                neg.add(f)
        return neg

    def members(self, gid: str) -> list[str]:
        if gid not in self._groups:
            g = self.cat.defs.get(gid)
            self._groups[gid] = self.cat.group_members(gid) if isinstance(g, GroupDef) else []
        return self._groups[gid]

    def unk(self, why: str) -> bool:
        self.unknown.add(why)
        return self.opt

    # -- conditions & interactions -------------------------------------------------------
    def cond(self, c: Condition, w: _W) -> bool:
        if c.has_item and w.inv.get(c.has_item, 0) <= 0:
            return False
        if c.has_item_in_group and not any(w.inv.get(m, 0) > 0 for m in self.members(c.has_item_in_group)):
            return False
        if c.flags_none and any(f in w.flags for f in c.flags_none):
            return False
        for f in c.flags_all:
            if f not in w.flags and not (f.startswith("sp_") and self.unk("actor")):
                return False
        if c.flag and c.flag not in w.flags:
            return False
        if c.flag_absent and c.flag_absent in w.flags:
            return False
        if c.quest_active and (c.quest_active not in w.qa or c.quest_active in w.qd):
            return False
        if c.quest_done and c.quest_done not in w.qd:
            return False
        if c.stat_at_least:
            # D04: the engine clamps every effective stat into [0, effective_max]: a requirement above the maximum
            # can never be met (a proven fact, not an undecided one); one at the floor is always met
            hi = self.rs.stats.effective_max
            if any(v > hi for v in c.stat_at_least.values()):
                return False
            above = {k: v for k, v in c.stat_at_least.items() if v > self.stat_floor.get(k, 0)}
            if above:
                self.stat_needs.update(f"{k} >= {v}" for k, v in sorted(above.items()))
                if self.stats_pessimistic or not self.unk("stat requirement"):
                    return False
        return True

    def heard(self, dl: str, node_id: str, w: _W) -> bool:
        """0.3.3: does a conversation come to this node now? The engine opens it with the first line whose condition holds."""
        for c, nodes in self._lines.get(dl, ()):
            if c is None or self.cond(c, w):
                if node_id in nodes:
                    return True
                if c is not None and lasting(c):
                    return False
        return dl not in self._lines

    def state(self, o: _Obj, w: _W) -> str:
        return w.objst.get((o.sid, o.pid), o.state0)

    def blocks(self, o: _Obj, state: str) -> bool:
        return isinstance(o.d, WorldObjectDef) and bool(o.d.blocks_movement.get(state, False))

    def group_of(self, o: _Obj, it) -> str | None:
        """Same rule as engine._group_for: a placement's open_group overrides unlock/open interactions that declare
        a group (or every unlock/open interaction when the definition declares none)."""
        if o.open_group and it.action in ("unlock", "open"):
            if it.open_group is not None or not any(x.open_group for x in getattr(o.d, "interactions", [])):
                return o.open_group
        return it.open_group

    def _relevant(self, o: _Obj) -> bool:
        d = o.d
        if o.pickup or o.container or d.kind in ("npc", "enemy", "encounter"):
            return True
        if isinstance(d, WorldObjectDef):
            return any(d.blocks_movement.values()) or any(it.ops for it in d.interactions)
        return False

    def options(self, o: _Obj, it, w: _W, state: str | None = None) -> list[str | None]:
        """[] = unavailable; [None] = available without spending; [item, ...] = spend one of these.

        Engine rules: offered only in ``from_states`` (if any) and never when ``to_state`` equals the current state."""
        cur = self.state(o, w) if state is None else state
        if it.from_states and cur not in it.from_states:
            return []
        if it.to_state is not None and it.to_state == cur:
            return []
        if it.check is not None and (self.checks in ("fail", "none") or (self.prefer_keys and o.keyed
                                                               and (o.sid, o.pid) not in self.checks_allowed_on)):
            return []
        if not self.cond(it.condition, w):
            return []
        if it.ops:
            i = o.d.interactions.index(it)
            if ("i", o.sid, o.pid, i) not in w.taken and not self.removable(f"{o.pid}:{it.action}", it.ops, w):
                return []
        if it.check is not None and it.check.tool_required and it.check.tool_group:
            if not any(w.inv.get(m, 0) > 0 for m in self.members(it.check.tool_group)):
                return []
        g = self.group_of(o, it)
        if g is None:
            return [None]
        held = sorted(m for m in self.members(g) if w.inv.get(m, 0) > 0)
        if not held:
            return []
        return held if it.consumes_key else [None]

    def accessible(self, o: _Obj, region: dict[str, set[Cell]], need: bool = False, w: "_W | None" = None) -> bool:
        if o.sid not in region or (self.off and (o.sid, o.pid) in self.off):
            return False
        if o.hidden and (o.relevant or need) and not self.revealed(o, w):
            return False
        sm = self.scenes[o.sid]
        if not sm.grid or o.cell is None:
            return True
        cells = region[o.sid]
        if o.cell in cells:
            return True
        return any(n in cells for n in neighbours(o.cell, self.adj))

    # -- region ----------------------------------------------------------------------
    def region(self, w: _W) -> dict[str, set[Cell]]:
        region: dict[str, set[Cell]] = {}
        blocked = {sid: {o.cell for o in sm.objs if o.cell is not None and self.blocks(o, self.state(o, w))}
                   for sid, sm in self.scenes.items()}

        def add(sid: str, cell: Cell | None) -> bool:
            sm = self.scenes.get(sid)
            if sm is None or cell is None:
                return False
            if not sm.grid:
                if sid in region:
                    return False
                region[sid] = {NOGRID}
                return True
            if cell in region.get(sid, ()):
                return False
            key = sid, cell, frozenset(blocked[sid])
            comp = self._regions.get(key)
            if comp is None:
                comp = flood(sm.m, [cell], self.adj, blocked[sid])  # type: ignore[arg-type]
                if len(self._regions) < 128 and len(comp) <= 4096:
                    self._regions[key] = comp
            if not comp:
                return False
            region.setdefault(sid, set()).update(comp)
            return True

        add(w.pos[0], w.pos[1])
        grew = True
        while grew:
            grew = False
            for t in self.c.transitions:
                if not t.two_way or not self.cond(t.condition, w):
                    continue
                a, b = self.points.get((t.from_scene, t.from_point)), self.points.get((t.to_scene, t.to_point))
                if self.at(region, t.from_scene, a) and add(t.to_scene, b):
                    grew = True
                if self.at(region, t.to_scene, b) and add(t.from_scene, a):
                    grew = True
        return region

    def at(self, region: dict[str, set[Cell]], sid: str, cell: Cell | None) -> bool:
        return cell is not None and sid in region and (cell in region[sid] or cell == NOGRID)

    # -- ops ---------------------------------------------------------------------------
    def nonmono(self, ops) -> bool:
        # F03: handing an item over loses it — a choice to explore, never a free monotone gain
        return any((op.op in FLAG_OPS and (not op.value or op.flag in self.neg_flags)) or op.op == "remove_item"
                   for op in ops)

    def removable(self, label: str | None, ops, w: _W) -> bool:
        """F03 (engine: effects.plan_removals): every remove_item of the list is covered by what the party holds
        (the search keeps one party inventory: who carries what is not modelled). No label: nothing to tell the author."""
        need: dict[str, int] = {}
        for op in ops:
            if op.op == "remove_item":
                need[op.item] = need.get(op.item, 0) + op.count
        if not need:
            return True
        self.rm_cond.update([label] if label else ())
        if any(w.inv.get(k, 0) < v for k, v in need.items()):
            return False
        self.rm_ok.update([label] if label else ())
        return True

    def apply_ops(self, ops, w: _W, sid: str | None = None) -> None:
        for op in ops:
            if op.op == "reveal_area" and sid is not None:
                f = f"@rv:{sid}:{op.area}"          # '@' never occurs in an author flag the search reads
                if f in self.reveal_used:
                    w.flags.add(f)
                continue
            if op.op == "remove_item":
                left = w.inv.get(op.item, 0) - op.count
                if left > 0:
                    w.inv[op.item] = left
                else:
                    w.inv.pop(op.item, None)
            elif op.op == "give_item":
                if op.item:
                    w.inv[op.item] = w.inv.get(op.item, 0) + op.count
                elif op.group and self.unk("group gift resolved at publication"):
                    for m in self.members(op.group):
                        w.inv[m] = w.inv.get(m, 0) + op.count
            elif op.op in FLAG_OPS:
                (w.flags.add if op.value else w.flags.discard)(op.flag)
            elif op.op == "start_quest":
                w.qa.add(op.quest)
            elif op.op == "spawn_encounter":
                key = "@enc:" + op.encounter          # '@' never occurs in a definition id
                w.inv[key] = w.inv.get(key, 0) + 1

    def complete_quest(self, qid: str, w: _W) -> None:
        """F18: a completed quest hands over its rewards — the engine's consequence (quests: rewards run through
        effects.apply_ops when the objective is met). A reward that is not there (no op, an unknown item, an empty
        group) gives nothing; a quest the search never completes gives nothing either."""
        w.qd.add(qid)
        b, q = self.quests[qid]
        rewards = [op for op in q.rewards if op.op != "give_item" or (op.item and op.item in self.cat.defs)
                   or (op.group and self.members(op.group))]
        self.apply_ops(rewards, w, getattr(b, "scene", None))

    def defeat_sources(self, targets: set[str], w: _W, region: dict[str, set[Cell]]) -> int:
        """Distinct characters of a target definition that can be fought now (engine counts their deaths):
        accessible enemy/NPC placements, members of accessible encounter placements, spawned encounters."""
        def members(enc_id: str) -> int:
            e = self.cat.defs.get(enc_id)
            return sum(m.count for m in getattr(e, "members", []) if m.ref in targets)
        n = 0
        for sm in self.scenes.values():
            for o in sm.objs:
                if not self.accessible(o, region, need=True, w=w):
                    continue
                if o.ref in targets and o.d.kind in ("enemy", "npc"):
                    n += 1
                elif o.d.kind == "encounter":
                    n += members(o.ref)
        for k, cnt in w.inv.items():
            if k.startswith("@enc:"):
                n += cnt * members(k[5:])
        return n

    def grant_contents(self, o: _Obj, w: _W) -> None:
        for it in o.contents:
            w.inv[it] = w.inv.get(it, 0) + 1
        if o.unresolved and self.unk("container contents resolved at publication"):
            for it in o.unresolved:
                w.inv[it] = w.inv.get(it, 0) + 1

    # -- quests ------------------------------------------------------------------------
    def objective_met(self, qid: str, w: _W, region: dict[str, set[Cell]]) -> bool:
        b, q = self.quests[qid]
        ob = q.objective
        if qid in self.count_cap:
            return False
        targets = set(self.members(ob.group)) if ob.group else set()
        if ob.target:
            targets.add(ob.target)
        if ob.type in ("collect", "deliver", "use_item"):
            return sum(w.inv.get(t, 0) for t in targets) >= ob.count and (
                ob.type != "deliver" or not ob.area or self._place_of_delivery(ob.area, w, region))
        if ob.type == "defeat":
            return self.defeat_sources(targets, w, region) >= ob.count
        if ob.type in ("interact", "dialogue"):
            n = sum(1 for sm in self.scenes.values() for o in sm.objs
                    if (o.ref in targets or (ob.type == "dialogue" and isinstance(o.d, NpcDef)
                                               and targets & set(o.d.dialogues))) and self.accessible(o, region, need=True, w=w))
            return n >= 1
        if ob.type == "visit":
            if ob.area in region and b.scene in (None, ob.area):
                return True                      # entering a scene with this id counts as well (quests._scene_entered)
            for sid, cells in region.items():
                if b.scene and sid != b.scene:
                    continue
                sm = self.scenes[sid]
                if ob.area is None:
                    if b.scene:
                        return True
                    continue
                for r in (sm.m.regions if sm.m else []):
                    if r.id == ob.area:
                        if not sm.grid or any(c in cells for rect in r.rects for c in rect.cells()):
                            return True
            return False
        if ob.type == "flag":
            return bool(ob.flag) and ob.flag in w.flags
        if ob.type == "quest":
            return bool(ob.target) and ob.target in w.qd
        return self.unk(f"objective type {ob.type}")

    def _place_of_delivery(self, area: str, w: _W, region: dict[str, set[Cell]]) -> bool:
        """The engine's rule (``quests.deliver_item``): beside the character placed under this code or inside the region
        of this code. A code nobody and nothing bears is a place where the thing can never be handed over."""
        for sid, cells in region.items():
            sm = self.scenes[sid]
            if any(o.pid == area and o.d.kind in ("npc", "enemy") and self.accessible(o, region, need=True, w=w) for o in sm.objs):
                return True
            if sm.grid and any(r.id == area and any(c in cells for rect in r.rects for c in rect.cells())
                               for r in (sm.m.regions if sm.m else [])):
                return True
        return False

    # -- closure -----------------------------------------------------------------------
    def closure(self, w: _W) -> tuple[dict[str, set[Cell]], list[tuple]]:
        use_checks = False      # checks (force, pick lock) only once nothing else progresses: key routes first
        for _ in range(10_000):
            region = self.region(w)
            changed = False
            branches: list[tuple] = []
            for sid in sorted(region):
                sm = self.scenes[sid]
                for o in sm.objs:
                    if not self.accessible(o, region, w=w):
                        continue
                    if o.pickup and ("p", sid, o.pid) not in w.taken:
                        w.taken.add(("p", sid, o.pid))
                        w.inv[o.ref] = w.inv.get(o.ref, 0) + 1
                        changed = True
                    if isinstance(o.d, WorldObjectDef):
                        if o.container and ("c", sid, o.pid) not in w.taken and self._contents_open(o, w):
                            w.taken.add(("c", sid, o.pid))
                            self.grant_contents(o, w)
                            changed = True
                        if self._advance(o, w, use_checks):
                            changed = True
                            continue
                        for i, it in enumerate(o.d.interactions):
                            opts = self.options(o, it, w)
                            if it.check is not None and self.checks == "either":
                                if opts and self._useful(o, i, it, w) and (it.to_state or o.container or self.matters(it.ops)):
                                    branches += [("try", ("interact", sid, o.pid, i, item), None) for item in opts]
                                continue
                            if not opts or (opts == [None] and not self.nonmono(it.ops)) or not self._useful(o, i, it, w):
                                continue
                            for item in opts:
                                branches.append(("interact", sid, o.pid, i, item))
                    if isinstance(o.d, NpcDef) and not (self.mute and (sid, o.pid) in self.mute):
                        for dl in o.d.dialogues:
                            dd = self.cat.defs.get(dl)
                            if not isinstance(dd, DialogueDef):
                                continue
                            for node_id, op in self._live_actions[dl]:
                                key = ("d", sid, o.pid, dl, node_id, op.id)
                                had = key in w.taken
                                if op.check is None or (self.checks == "pass" and not op.fail_ops):
                                    if had:
                                        continue
                                    lost = None
                                else:
                                    lost = ("f", *key[1:])      # the bad end of a risky answer: its own consequences
                                    if had and lost in w.taken:
                                        continue
                                if not self.cond(op.condition, w) or not self.heard(dl, node_id, w):
                                    continue
                                if not had and not self.removable(f"{dl}:{op.id}", op.ops, w):
                                    continue
                                ends = [(key, op.ops)]
                                if lost is not None:
                                    good, bad = [] if had else ends, []
                                    if op.fail_ops and lost not in w.taken and self.removable(None, op.fail_ops, w):
                                        bad = [(lost, op.fail_ops)]
                                    if self.checks == "either":
                                        two = [("ops", *x[0]) if x and self.matters(x[0][1]) else None for x in (good, bad)]
                                        if any(two) and not had and lost not in w.taken:
                                            branches.append(("try", *two))
                                        continue
                                    if self.checks == "pass" and self.alone and self.matters(op.fail_ops):
                                        if not had and lost not in w.taken:     # one end or the other, never both
                                            branches += [("ops", *x) for x in (*good, *bad)]
                                        continue
                                    ends = [*good, *bad] if self.checks == "pass" else bad if self.checks == "fail" else []
                                for k, ops in ends:
                                    if not ops:
                                        continue
                                    if self.nonmono(ops):
                                        branches.append(("ops", k, ops))
                                        continue
                                    w.taken.add(k)
                                    self.apply_ops(ops, w, sid)
                                    changed = True
                for t in sorted(sm.s.triggers, key=lambda t: (t.order, t.id)):
                    key = ("t", sid, t.id)
                    if key in w.taken or not self._trigger_source(t, sm, region, w) or not self.cond(t.condition, w):
                        continue
                    if not self.removable(f"{sid}:{t.id}", t.ops, w):
                        continue
                    if self.nonmono(t.ops):
                        branches.append(("ops", key, tuple(t.ops)))
                        continue
                    w.taken.add(key)
                    self.apply_ops(t.ops, w, sid)
                    changed = True
            for qid in sorted(self.quests):
                if qid in w.qa and qid not in w.qd and self.objective_met(qid, w, region):
                    if qid in self.neg_quests or self.nonmono(self.quests[qid][1].rewards):
                        branches.append(("quest", qid))
                        continue
                    self.complete_quest(qid, w)
                    changed = True
            if changed:
                use_checks = False
                continue
            if not use_checks and self.checks != "either":
                use_checks = True
                continue
            for t in self.c.transitions:
                if t.two_way or not self.cond(t.condition, w):
                    continue
                a, b = self.points.get((t.from_scene, t.from_point)), self.points.get((t.to_scene, t.to_point))
                if self.at(region, t.from_scene, a) and b is not None:
                    branches.append(("move", t.to_scene, b, t.id))
            return region, branches
        raise RuntimeError("closure did not converge")

    def _gain(self, o: _Obj, i: int, it, w: _W) -> bool:
        return bool(it.ops and ("i", o.sid, o.pid, i) not in w.taken) or \
            (o.container and it.action in GATES and ("c", o.sid, o.pid) not in w.taken)

    def _useful(self, o: _Obj, i: int, it, w: _W) -> bool:
        """A branching interaction (spends a key / loses a flag) is worth exploring when it gains something or
        changes the state without making a passable object block."""
        if self._gain(o, i, it, w):
            return True
        cur = self.state(o, w)
        return bool(it.to_state) and (self.blocks(o, cur) or not self.blocks(o, it.to_state))

    def _contents_open(self, o: _Obj, w: _W) -> bool:
        """engine._container_open: no open/search gate, or the state is one an open/search leads to."""
        gates = [it for it in o.d.interactions if it.action in ("open", "search")]
        return not gates or any(it.to_state is not None and it.to_state == self.state(o, w) for it in gates)

    def _advance(self, o: _Obj, w: _W, use_checks: bool = True, max_depth: int = 8) -> bool:
        """Monotone progress on one object through a bounded chain of free (non-spending) interactions:
        reach a passable state of a blocking object (e.g. locked -unlock-> closed -open-> open), or perform a
        not-yet-used gain (ops / container contents) without ever making a passable object block.
        Routes without checks are tried first; the route that proved an opening is recorded (key/free/check)."""
        cur = self.state(o, w)
        cur_blocks = self.blocks(o, cur)
        for allow_checks in ((False, True) if use_checks else (False,)):
            prev: dict[str, tuple | None] = {cur: None}
            depth = {cur: 0}
            q = deque([cur])
            found: tuple[str, tuple | None] | None = None
            while q and found is None:
                st = q.popleft()
                if cur_blocks and st != cur and not self.blocks(o, st):
                    found = (st, None)
                    break
                if depth[st] >= max_depth:
                    continue
                for i, it in enumerate(o.d.interactions):
                    if it.check is not None and not allow_checks:
                        continue
                    if self.options(o, it, w, st) != [None] or self.nonmono(it.ops):
                        continue
                    nxt = it.to_state or st
                    if not cur_blocks and self.blocks(o, nxt):
                        continue
                    if self._gain(o, i, it, w):
                        found = (st, (i, it))
                        break
                    if nxt not in prev:
                        prev[nxt] = (st, i, it)
                        depth[nxt] = depth[st] + 1
                        q.append(nxt)
            if found is None:
                continue
            st, last = found
            path: list[tuple[int, Any]] = []
            x = st
            while prev[x] is not None:
                p_st, i, it = prev[x]  # type: ignore[misc]
                path.append((i, it))
                x = p_st
            path.reverse()
            if last is not None:
                path.append(last)
            for i, it in path:
                self._interact(o, i, it, w, None)
            if cur_blocks and not self.blocks(o, self.state(o, w)):
                self.routes.setdefault((o.sid, o.pid), set()).add(self._route_label(o, [it for _, it in path]))
            return True
        return False

    def _route_label(self, o: _Obj, its: list) -> str:
        if any(it.check is not None for it in its):
            return "check"
        if any(self.group_of(o, it) for it in its):
            return "key"
        if any(it.condition.has_item or it.condition.has_item_in_group for it in its):
            return "item"
        if any(it.condition != Condition() for it in its):
            return "condition"
        return "free"

    def _interact(self, o: _Obj, i: int, it, w: _W, spend: str | None) -> None:
        if spend is not None:
            w.inv[spend] -= 1
            if w.inv[spend] <= 0:
                del w.inv[spend]
        if it.to_state:
            w.objst[(o.sid, o.pid)] = it.to_state
        if it.ops and ("i", o.sid, o.pid, i) not in w.taken:
            w.taken.add(("i", o.sid, o.pid, i))
            self.apply_ops(it.ops, w, o.sid)
        if o.container and it.action in GATES and ("c", o.sid, o.pid) not in w.taken:
            w.taken.add(("c", o.sid, o.pid))
            self.grant_contents(o, w)

    def _trigger_source(self, t, sm: _SceneM, region: dict[str, set[Cell]], w: "_W | None" = None) -> bool:
        if t.source == "area":
            if not sm.grid:
                return True
            cells = region.get(sm.s.id, set())
            return any(c in cells for r in t.area for c in r.cells())
        if t.source == "object":
            o = next((o for o in sm.objs if o.pid == t.object_id), None)
            return o is not None and self.accessible(o, region, w=w)
        if t.source == "dialogue":
            return self.unk("dialogue-sourced trigger")
        return True

    def apply_branch(self, w: _W, br: tuple) -> None:
        kind = br[0]
        if kind == "move":
            w.pos = (br[1], br[2])
        elif kind == "interact":
            _, sid, pid, i, item = br
            o = next(o for o in self.scenes[sid].objs if o.pid == pid)
            it = o.d.interactions[i]
            was = self.blocks(o, self.state(o, w))
            self._interact(o, i, it, w, item)
            if was and not self.blocks(o, self.state(o, w)):
                self.routes.setdefault((o.sid, o.pid), set()).add("key" if item else self._route_label(o, [it]))
        elif kind == "ops":
            w.taken.add(br[1])
            self.apply_ops(br[2], w, br[1][1])      # keys ("d"|"t", scene, ...)
        elif kind == "quest":
            self.complete_quest(br[1], w)

    def anchor(self, region: dict[str, set[Cell]]) -> tuple:
        sid = min(region)
        return (sid, min(region[sid]))


def _label(br: tuple, end: int | None = None) -> str:
    if end is not None:
        return f"{('pass', 'fail')[end]} {br[1][-1] if br[0] == 'ops' else br[2]}"
    return {"move": lambda: f"one-way transition {br[3]}", "interact": lambda: f"use {br[2]}" + (f" spending {br[4]}" if br[4] else ""),
            "ops": lambda: f"choose {br[1][-1]}", "quest": lambda: f"complete {br[1]}"}[br[0]]()


@dataclass
class _Result:
    complete: bool
    states: int
    terminal: bool
    softlock: list[str] | None
    opened: set = field(default_factory=set)
    frontier: dict = field(default_factory=dict)      # (sid,pid) -> state reached next to it (locked)
    tfrontier: dict = field(default_factory=dict)     # transition id -> state at its source, condition false
    tused: set = field(default_factory=set)           # transition ids whose condition holds at their source
    held: set = field(default_factory=set)
    done: set = field(default_factory=set)
    active: set = field(default_factory=set)
    met_ever: set = field(default_factory=set)
    reached: set = field(default_factory=set)         # accessible objects (sid, pid)
    scenes: set = field(default_factory=set)
    stuck: list = field(default_factory=list)         # states no ending can be reached from, nearest to the start first
    safe: bool = False                                # an ending can be reached from the start, however the checks end


def _search(model: _Model, start: tuple, max_states: int, story: bool, first: _W | None = None) -> _Result:
    """Every state a party can come to from the start (or from ``first``). With ``checks="either"`` a check is a move with
    two ends nobody chooses: the party is safe there only when it is safe after both of them."""
    w0 = first or _W(_St(start, (), frozenset(), frozenset(), frozenset(), frozenset(), frozenset()))
    for qid, (b, q) in model.quests.items():
        if q.activation == "initial":
            w0.qa.add(qid)
    res = _Result(True, 0, False, None)
    index: dict[_St, int] = {}
    parent: list[tuple[int, str] | None] = []
    terminal_flags: list[bool] = []
    edges: list[list[int]] = []
    tries: list[list[list[int | None]]] = []        # per state: [state after success, state after failure] of a check
    states: list[_St] = []
    queue: deque[tuple[_W, tuple[int, str] | None, tuple[int, int] | None]] = deque([(w0, None, None)])

    def link(par: tuple[int, str] | None, end: tuple[int, int] | None, idx: int) -> None:
        if par is not None and end is None:
            edges[par[0]].append(idx)
        elif par is not None and end is not None:
            tries[par[0]][end[0]][end[1]] = idx
    while queue:
        w, par, end = queue.popleft()
        region, branches = model.closure(w)
        st = w.freeze(model.anchor(region))
        if st in index:
            link(par, end, index[st])
            continue
        if len(index) >= max_states:
            res.complete = False
            break
        idx = len(index)
        index[st] = idx
        states.append(st)
        parent.append(par)
        edges.append([])
        tries.append([])
        link(par, end, idx)
        term = any(model.scenes[sid].terminal for sid in region)
        terminal_flags.append(term)
        res.terminal |= term
        res.scenes.update(region)
        res.held.update(w.inv)
        res.done.update(w.qd)
        res.active.update(w.qa)
        for qid in model.quests:
            if model.objective_met(qid, w, region):
                res.met_ever.add(qid)
        for sid in region:
            for o in model.scenes[sid].objs:
                if model.accessible(o, region, w=w):
                    res.reached.add((sid, o.pid))
                    if model.blocks(o, model.state(o, w)):
                        res.frontier.setdefault((sid, o.pid), st)
                    elif model.blocks(o, o.state0):
                        res.opened.add((sid, o.pid))
        for t in model.c.transitions:
            if model.at(region, t.from_scene, model.points.get((t.from_scene, t.from_point))):
                if model.cond(t.condition, w):
                    res.tused.add(t.id)
                else:
                    res.tfrontier.setdefault(t.id, st)
        for br in branches:
            ends = [(br, None)]
            if br[0] == "try":
                tries[idx].append([None, None])
                ends = [(x, (len(tries[idx]) - 1, side)) for side, x in enumerate(br[1:]) if x is not None]
            for x, end in ends:
                w2 = _W(st)
                model.apply_branch(w2, x)
                queue.append((w2, (idx, _label(x, end[1] if end else None)), end))
    res.states = len(index)
    if story and res.complete:
        good = {i for i, t in enumerate(terminal_flags) if t}
        rev: dict[int, list[int]] = {}
        for a, outs in enumerate(edges):
            for b in [*outs, *(e for t in tries[a] if None not in t for e in t if e is not None)]:
                rev.setdefault(b, []).append(a)
        q = deque(good)
        while q:
            x = q.popleft()
            for y in rev.get(x, []):
                if y not in good and (x in edges[y] or any(set(t) <= good for t in tries[y])):
                    good.add(y)
                    q.append(y)
        bad = [i for i in range(len(edges)) if i not in good]
        res.stuck, res.safe = [states[i] for i in bad], 0 in good
        if bad and res.terminal:
            path: list[str] = []
            cur: int | None = bad[0]
            while cur is not None and parent[cur] is not None:
                p = parent[cur]
                path.append(p[1])  # type: ignore[index]
                cur = p[0]  # type: ignore[index]
            res.softlock = list(reversed(path))
    return res


def _needs_party_stats(c: Campaign, maps: dict[str, MapDef], catalog: Catalog, rs: rules_mod.Ruleset, start: tuple,
                       max_states: int, story: bool, goal) -> bool:
    """Audit-2 P4: True when the goal is reached optimistically but NOT once stat requirements above the allowed
    party's floor count as unmet (every other undecided fact still optimistic): a legal party cannot finish."""
    m = _Model(c, maps, catalog, rs, opt=True, stats_pessimistic=True)
    if not any(cond.stat_at_least for cond in m._all_conditions()):
        return False
    r = _search(m, start, max_states, story)
    return r.complete and not goal(r) and bool(m.stat_needs)


@dataclass
class _Failure:
    """What a party that fails risky checks is left with (a check is one try per hero under unchanged conditions,
    §3.1/D34: a whole party can fail it for good)."""
    unknown: bool = False                             # the search stopped at its limit: nothing is proven
    ending: bool = True                               # an ending can be reached however the checks end
    lost: dict = field(default_factory=dict)          # required quest that can be failed -> "ending" | "stuck" | "unknown"
    path: str = ""                                    # how the party gets stuck


def _failing_party(c: Campaign, maps: dict[str, MapDef], catalog: Catalog, rs: rules_mod.Ruleset, start: tuple,
                   max_states: int, story: bool, proven: set[str]) -> _Failure:
    """Audit-2 P4, W23. ``proven``: required quests that can be completed while the checks succeed. One that needs a check
    is a dead end only when some party — whichever checks it passed before — is left without any ending. The endings
    an author gives to those who failed are ways on like any other."""
    m = _Model(c, maps, catalog, rs, opt=False, checks="none")
    sure = _search(m, start, max_states, story)
    if not sure.complete:
        return _Failure(unknown=True)
    risky = sorted(proven - sure.done)
    lost = sure                                       # every check fails; the same search when no failure changes anything
    if any(o.check and m.matters(o.fail_ops) for xs in m._live_actions.values() for _, o in xs):
        lost = _search(_Model(c, maps, catalog, rs, opt=False, checks="fail"), start, max_states, story)
    out = _Failure(unknown=not lost.complete, ending=sure.terminal or lost.terminal)
    if not story or not (risky or out.ending and not sure.terminal):
        out.lost = dict.fromkeys(risky, "stuck")
        return out
    limit = min(max_states, FAILURE_STATES)
    stuck, path = lost.stuck, lost.softlock
    if out.ending and (not stuck or not sure.terminal):
        e = _search(_Model(c, maps, catalog, rs, opt=False, checks="either"), start, limit, story)
        if e.complete:
            out.ending = e.safe
            stuck, path = (stuck, path) if stuck else (e.stuck, e.softlock)
        else:
            out.unknown = True
    if out.ending and not stuck:
        out.lost = dict.fromkeys(risky, "unknown" if out.unknown else "ending")
        return out
    # Somebody is stuck. The tasks to blame are those whose completion would have opened a way from there.
    blamed: set[str] = set()
    for st in stuck[:4]:
        for q in risky:
            if q not in blamed and q not in st.qd:
                w = _W(st)
                m.complete_quest(q, w)
                if _search(m, start, BLAME_STATES, story, first=w).terminal:
                    blamed.add(q)
    level = "stuck"
    if out.ending and m.unknown:
        # an undecided fact (a characteristic every allowed party has at least that much of is decided) may still help
        level = "unknown"
        for ends in ("fail", "either"):
            o = _search(_Model(c, maps, catalog, rs, opt=True, stats_pessimistic=True, checks=ends), start, limit, story)
            if o.complete and o.stuck:
                level = "stuck"
                break
    out.path = " -> ".join(path or [])
    out.lost = {q: level if not blamed or q in blamed else "ending" if out.ending else "stuck" for q in risky}
    return out


def _reachability(c: Campaign, maps: dict[str, MapDef], catalog: Catalog, rs: rules_mod.Ruleset, sink: _Sink,
                  max_states: int) -> None:
    story = c.kind == "story"
    start_sm = next(s for s in c.scenes if s.id == c.start_scene)
    pess = _Model(c, maps, catalog, rs, opt=False)
    start_cell = pess.points.get((c.start_scene, c.start_point or "")) if c.start_point else None
    if start_cell is None:
        if pess.scenes[start_sm.id].grid:
            return
        start_cell = NOGRID
    start = (c.start_scene, start_cell)
    rp = _search(pess, start, max_states, story)
    exact = not pess.unknown
    ro = rp
    opt = pess
    if not exact:
        opt = _Model(c, maps, catalog, rs, opt=True)
        ro = _search(opt, start, max_states, story)
    unknown_note = f" (undecided: {', '.join(sorted(pess.unknown))})" if pess.unknown else ""
    limit = not rp.complete or not ro.complete
    if limit:
        sink.add("warning", "analysis_limit",
                 f"could not be checked completely: the search stopped at {max_states} states, so reachability is NOT "
                 "proven (and neither is any dead end) — play the story through yourself", None)
    for sid, sm in pess.scenes.items():
        if not sm.grid:
            sink.add("warning", "geometry_not_verified",
                     f"scene '{sm.s.name}' has no grid: reachability inside it is structural only", sid)
    required = {qid for qid in rp.done if qid in pess.quests and not pess.quests[qid][1].optional}
    failing = _failing_party(c, maps, catalog, rs, start, max_states, story, required) \
        if rp.complete and (required or (story and rp.terminal)) else _Failure()
    if failing.unknown or "unknown" in failing.lost.values():
        sink.add("warning", "failure_not_checked",
                 "could not be checked completely: what awaits a party that fails a risky check. This is not a proven dead "
                 "end — play the story through with failed checks yourself", None,
                 next((q for q in sorted(failing.lost) if failing.lost[q] == "unknown"), None))
    # endings
    proven_dead = False
    if story:
        if rp.terminal and rp.complete:
            sink.add("ok", "terminal_reachable", f"an ending is reachable from the start ({rp.states} states checked)")
        elif rp.terminal:
            sink.add("ok", "terminal_reachable", "an ending is reachable from the start")
        elif not ro.terminal and ro.complete:
            proven_dead = True
            sink.add("error", "no_terminal_reachable", "no terminal scene can be reached from the start" + unknown_note,
                     c.start_scene)
        elif _needs_party_stats(c, maps, catalog, rs, start, max_states, story, lambda r: r.terminal):
            proven_dead = True
            sink.add("error", "ending_needs_party_stats",
                     "every ending needs a hero with " + ", ".join(sorted(pess.stat_needs))
                     + " — an allowed party may have no such hero (custom heroes start at "
                     + ", ".join(f"{k} {pess.stat_floor[k]}" for k in sorted({n.split(" ")[0] for n in pess.stat_needs}))
                     + "); add another way or restrict the party", c.start_scene)
        elif not limit:
            sink.add("warning", "analysis_limit", "an ending is reachable only under undecided conditions" + unknown_note,
                     c.start_scene)
        if rp.terminal and not failing.ending:
            sink.add("error", "ending_needs_check",
                     "every way to an ending passes a risky check; each hero has one try, so a party for which it ends "
                     "the other way is stuck for good — add a key, a condition, another way or an ending for those who failed",
                     c.start_scene)
        if rp.softlock is not None and rp.terminal:
            how = " -> ".join(rp.softlock) or "the start"
            level = "error" if exact and rp.complete else "warning"
            sink.add(level, "soft_lock", f"after: {how} — no ending can be reached any more" + (unknown_note if level == "warning" else ""),
                     c.start_scene)
        elif ro is not rp and ro.softlock is not None and ro.terminal:
            # spec-validate#4: a dead end that exists only when an undecided fact turns out true (a hidden key that
            # an event may reveal, a stat requirement…) was silently dropped; it is not proven, so it is a warning
            how = " -> ".join(ro.softlock) or "the start"
            sink.add("warning", "soft_lock", f"possible: after {how} no ending can be reached any more if the "
                     "undecided facts turn out true" + unknown_note, c.start_scene)
        elif rp.terminal and rp.complete and exact:
            sink.add("ok", "no_soft_lock", "no reachable state loses every ending")
    # which route proved each opened door (key routes are tried before checks)
    for (sid, pid) in sorted(rp.opened):
        o = next(o for o in pess.scenes[sid].objs if o.pid == pid)
        routes = pess.routes.get((sid, pid), set())
        if not routes:
            continue
        names = {"key": "a key", "item": "a required item", "condition": "a met condition (flag/quest)",
                 "free": "a free action", "check": "a check"}
        order = ["key", "item", "condition", "free", "check"]
        how = " / ".join(names[r] for r in order if r in routes)
        if routes == {"check"} and o.keyed:
            how += " only (its key route was not proved)"
        sink.add("ok", "door_route", f"'{o.d.name}' ({pid}) is proved openable via {how}", sid, pid)
        if routes == {"check"}:
            # §3.1 / D34: a risky check is one try per hero under unchanged conditions — a failed party may be
            # locked out for good unless the author prepares another way (key, flag, alternative path)
            sink.add("warning", "check_only_route",
                     f"'{o.d.name}' ({pid}) opens only through a risky check: every hero has one try; "
                     "prepare a key, a condition or another path so a failure is not a dead end", sid, pid)
    # doors that never open
    for (sid, pid), st in sorted(ro.frontier.items()):
        if (sid, pid) in ro.opened or (sid, pid) in rp.opened:
            continue
        o = next(o for o in pess.scenes[sid].objs if o.pid == pid)
        if not any(not pess.blocks(o, it.to_state) for it in getattr(o.d, "interactions", []) if it.to_state):
            continue            # a permanent obstacle, not a door
        code, msg = _diagnose_door(pess, o, st, rp, maps)
        level = "error" if proven_dead or (not story and code == "key_behind_own_door") else "warning"
        sink.add(level, code, msg, sid, pid)
    # spec-validate#4: hidden placements that nothing can ever reveal (the engine never lets players take or use them)
    for sid, sm in pess.scenes.items():
        for o in sm.objs:
            if o.hidden and o.relevant and o.reveal == "never":
                sink.add("warning", "hidden_never_revealed",
                         f"'{o.d.name}' ({o.pid}) is hidden and nothing in the campaign reveals it (no reveal_area "
                         "covers its cell and it does not block the way): players can never find or use it", sid, o.pid)
    # A09: somebody with a gift, a task or a story flag nobody can ever get from them (the reason of the errors, if any)
    for sid, pid in sorted(pess.mute):
        o = next(o for o in pess.scenes[sid].objs if o.pid == pid)
        if pess.gifts(o):
            sink.add("warning", "npc_gone_on_entry",
                     f"'{o.d.name}' leaves or falls silent the moment the party enters and never comes back: nobody can "
                     "talk to them, so what the conversation gives is lost — let the party talk first or bring them back", sid, pid)
    # 0.3.3 W08: a scene no play can enter. Another ending being reachable used to hide a forgotten one completely
    if story and not proven_dead and ro.complete:
        for s in c.scenes:
            if s.id not in ro.scenes:
                ending = s.role == "terminal" or s.outcome is not None
                sink.add("warning", "ending_never_reached" if ending else "scene_never_reached",
                         f"scene '{s.name}' can never be entered: no passage leads to it, or its condition is never met",
                         s.id, s.id)
    # conditional transitions reached but never usable while no ending can be reached: name each one
    if proven_dead:
        for t in c.transitions:
            if t.id in ro.tfrontier and t.id not in ro.tused and t.id not in rp.tused:
                code, msg = _diagnose_condition(pess, t)
                sink.add("error", code, msg, t.from_scene, t.id)
    # quests
    for qid, (b, q) in pess.quests.items():
        mandatory = not q.optional
        if qid in pess.count_cap:
            most, ob = pess.count_cap[qid], q.objective
            each = {"visit": "place (coming back does not count)", "interact": "object", "dialogue": "answer"}[ob.type]
            sink.add("error" if mandatory else "warning", "quest_count_too_high",
                     f"quest '{q.name}' asks for {ob.count}, but the game counts each {each} once: {most} at most, so the "
                     f"quest can never be finished — set the number to {most} in the goal of the quest", b.scene, qid)
            continue
        if qid in rp.done:
            if failing.lost.get(qid) == "stuck":
                sink.add("error", "quest_needs_check",
                         f"quest '{q.name}' depends on how a risky check ends; a party for which it ends the other way "
                         "is stuck for good" + (f" (after: {failing.path})" if failing.path else "")
                         + " — add another way to complete it or a way to an ending for those who failed", b.scene, qid)
                continue
            if failing.lost.get(qid) == "ending":
                sink.add("warning", "quest_failure_has_ending",
                         f"quest '{q.name}' can be failed for good: it depends on a risky check. An ending can still be reached "
                         "then. If this is what you want, change nothing; if not, add another way to complete it",
                         b.scene, qid)
            sink.add("ok", "quest_reachable", f"quest '{q.name}' can be completed after it is given", b.scene, qid)
            continue
        if qid in ro.done and mandatory and _needs_party_stats(c, maps, catalog, rs, start, max_states, story,
                                                               lambda r, q=qid: q in r.done):
            sink.add("error", "quest_needs_party_stats",
                     f"quest '{q.name}' needs a hero with " + ", ".join(sorted(pess.stat_needs))
                     + " — an allowed party may have no such hero; add another way or restrict the party", b.scene, qid)
            continue
        if qid in ro.done and not limit:
            sink.add("warning", "analysis_limit", f"quest '{q.name}' is completable only under undecided conditions"
                     + unknown_note, b.scene, qid)
            continue
        if limit:
            continue
        lvl = "error" if mandatory else "warning"
        if qid not in ro.active:
            sink.add(lvl, "quest_never_activated", f"quest '{q.name}' is never given", b.scene, qid)
        elif qid in ro.met_ever:
            sink.add(lvl, "quest_target_before_activation",
                     f"quest '{q.name}': its target is reachable only before the quest is given", b.scene, qid)
        else:
            sink.add(lvl, "quest_unreachable", f"quest '{q.name}': its target cannot be reached after it is given",
                     b.scene, qid)
    # F03: a hand-over choice the party reaches but never while carrying what it takes
    if not limit:
        for label in sorted((pess.rm_cond | opt.rm_cond) - pess.rm_ok - opt.rm_ok):
            sink.add("warning", "remove_item_without_item",
                     f"'{label}' takes an item from the hero, but whenever it can be chosen nobody carries it: "
                     "it can never be used", None, label)
    if not limit and exact:
        sink.add("ok", "dependency_search", f"dependency search complete: {rp.states} states, no undecided facts")


def _gone_givers(model: _Model, items: set[str]) -> str | None:
    """A09: the characters who give one of these items and are gone before anybody can speak to them, when nobody else on
    the scenes gives it in a conversation; None = that is not the reason."""
    givers = [o for sm in model.scenes.values() for o in sm.objs
              if any(op.op == "give_item" and ({op.item} | set(model.members(op.group or ""))) & items for op in model.gifts(o))]
    if not givers or any((o.sid, o.pid) not in model.mute for o in givers):
        return None
    return ", ".join(f"'{o.d.name}' in scene '{model.scenes[o.sid].s.name}'" for o in givers)


GONE_ADVICE = ("leaves or falls silent the moment the party enters and never comes back: let the party talk first, bring the "
               "character back or put another key on the way")


def _diagnose_condition(model: _Model, t) -> tuple[str, str]:
    """Why a conditional transition the party reaches is never usable (reported only when no ending is reachable)."""
    cond = t.condition
    items = set(model.members(cond.has_item_in_group)) if cond.has_item_in_group else set()
    if cond.has_item:
        items.add(cond.has_item)
    name = f"transition '{t.id}'"
    if items:
        sources = [o for sm in model.scenes.values() for o in sm.objs
                   if (o.pickup and o.ref in items) or (items & set(o.contents)) or (items & set(o.unresolved))]
        gifts = any(op.op == "give_item" and (op.item in items or (op.group and set(model.members(op.group)) & items))
                    for sm in model.scenes.values()
                    for ops in [*(tr.ops for tr in sm.s.triggers),
                                *(it.ops for o in sm.objs for it in getattr(o.d, "interactions", []) or [])]
                    for op in ops)
        if sources and not gifts and all(o.hidden and o.reveal == "never" for o in sources):
            where = ", ".join(f"'{o.pid}' in scene '{o.sid}'" for o in sources)
            return "key_hidden", (f"{name} needs {', '.join(sorted(items))}, but every source of it is hidden and "
                                  f"nothing in the campaign reveals it ({where}): players can never pick it up")
        gone = _gone_givers(model, items) if not sources and not gifts else None
        if gone:
            what = ", ".join(sorted(f"'{model.cat.defs[i].name}'" if i in model.cat.defs else i for i in items))
            return "key_giver_gone", f"{name} needs {what}, but the only one who gives it, {gone}, {GONE_ADVICE}"
    return "transition_never_usable", f"{name}: its condition is never met while the party can reach it"


def _diagnose_door(model: _Model, door: _Obj, st: _St, res: _Result, maps) -> tuple[str, str]:
    groups = sorted({g for it in door.d.interactions for g in [model.group_of(door, it)] if g})
    name = f"'{door.d.name}' ({door.pid})"
    if not groups:
        return "door_never_opens", f"{name} never opens: its opening conditions are never met"
    members = {m for g in groups for m in model.members(g)}
    if members & res.held:
        return "key_in_one_way_branch", (f"{name}: a key of {', '.join(groups)} can be obtained, but never while the "
                                         f"door is still reachable (one-way branch or key spent elsewhere)")
    sources = [o for sm in model.scenes.values() for o in sm.objs
               if (o.pickup and o.ref in members) or (members & set(o.contents)) or (members & set(o.unresolved))
               or any(op.op == "give_item" and op.item in members for it in getattr(o.d, "interactions", []) for op in it.ops)]
    trig = [t for sm in model.scenes.values() for t in sm.s.triggers
            if any(op.op == "give_item" and (op.item in members or op.group in groups) for op in t.ops)]
    gone = _gone_givers(model, members) if not sources and not trig else None
    if gone:
        return "key_giver_gone", f"{name}: the only one who gives a key of {', '.join(groups)}, {gone}, {GONE_ADVICE}"
    if not sources and not trig:
        return "key_missing", f"{name}: no member of {', '.join(groups)} exists anywhere in the campaign"
    if not trig and all(o.hidden and o.reveal == "never" for o in sources):
        where = ", ".join(f"'{o.pid}' in scene '{o.sid}'" for o in sources)
        return "key_hidden", (f"{name}: every key of {', '.join(groups)} is hidden and nothing in the campaign reveals "
                              f"it ({where}): players can never pick it up")
    w = _W(st)
    w.objst[(door.sid, door.pid)] = next(it.to_state for it in door.d.interactions
                                          if it.to_state and not model.blocks(door, it.to_state))
    region = model.region(w)
    if any(model.accessible(o, region, w=w) for o in sources):
        return "key_behind_own_door", f"{name}: its only key ({', '.join(groups)}) lies behind the door itself"
    return "key_unreachable", f"{name}: every key of {', '.join(groups)} lies in a place that cannot be reached"


# ------------------------------------------------------------------------------ public entry points

# ------------------------------------------------------------------------------ audit F08: enemies out of reach

def _out_of_reach_enemies(c: Campaign, maps: dict[str, MapDef], catalog: Catalog, rs: rules_mod.Ruleset,
                          sink: _Sink) -> None:
    """An enemy (or an encounter) placed where no hero can ever reach striking distance of it and it can never reach
    a hero (``app.game.reach``, the rule the engine plays by: changeable geometry — doors that open, things that can be
    carried away — counts as passable; ranges are pure distances, no line of sight; the heroes' longest strike is the
    longest weapon/offensive ability/offensive consumable the campaign can give them). The engine does not hold a
    party in such a fight, but the enemy is dead content: WARNING ``enemy_out_of_reach``; an ERROR when it is the
    target of a required «defeat» task and no placement of it can be reached (the task could never be done)."""
    from app.game import reach
    from app.game.catalog import EncounterDef, EnemyDef
    from app.game.catalog import ConsumableDef
    found, _ = referenced_defs(c, maps, catalog)
    holdable = [r for r in found if isinstance(catalog.defs.get(r), (WeaponDef, ConsumableDef))]
    for r in found:                                     # abilities a hero can have: its class's
        d = catalog.defs.get(r)
        if isinstance(d, ClassDef):
            holdable += list(d.abilities)
    hero_range = reach.refs_range(catalog, sorted(set(holdable)), 1)
    adj = adjacency(rs)
    required_targets = set()
    for r in found:
        q = catalog.defs.get(r)
        if isinstance(q, QuestDef) and not q.optional and q.objective.type == "defeat" and q.objective.target:
            required_targets.add(q.objective.target)
    lost: dict[str, list[tuple[str, str]]] = {}
    reached: set[str] = set()
    # F16/E2: a blocker opens only with what the heroes can really come to hold (its key group, has_item, required
    # tool): a key inside a chest nobody can open is no key
    access = _accessible_items(c, maps, found, catalog, adj)
    for sid, pid in access.shut:
        sink.add("warning", "container_never_opens",
                 f"'{pid}' can never be opened: no key, tool or action the heroes can get opens it, so what lies "
                 "inside is out of reach for good", sid, pid)

    for s in c.scenes:
        m = maps.get(map_key(s.map_id, s.map_version))
        if m is None or m.grid is None:
            continue
        eff = effective_placements(s, m)
        solid, heroes = access.solid[s.id], access.heroes[s.id]
        if not heroes:
            continue                                    # no point to arrive at: reported by the structure checks
        for p in eff:
            d = catalog.defs.get(p.ref)
            if p.cell is None or not isinstance(d, (EnemyDef, EncounterDef)):
                continue
            refs = [p.ref] if isinstance(d, EnemyDef) else sorted({mb.ref for mb in d.members})
            rng = max([reach.foe_range(catalog, r) for r in refs] + [0])
            cell = (p.cell.x, p.cell.y)
            foes = reach.flood(m.grid.cols, m.grid.rows, m.blocked, adj, [cell], solid.__contains__)
            if reach.sides_meet(m.grid.cols, m.grid.rows, adj, heroes, hero_range, foes, rng):
                reached.update(refs)
                continue
            for r in refs:
                lost.setdefault(r, []).append((s.id, p.id))
            sink.add("warning", "enemy_out_of_reach",
                     f"enemy '{p.id}' on scene '{s.name}' is walled off: no hero can ever reach striking distance of "
                     f"it and it can never reach a hero — the fight never happens (open a way, give a ranged attack "
                     f"or move it)", s.id, p.id)
    for r, where in sorted(lost.items()):
        if r in required_targets and r not in reached:
            for sid, pid in where:
                sink.add("error", "enemy_out_of_reach_required",
                         f"enemy '{pid}' is the target of a required task but nobody can ever fight it", sid, pid)


def anonymise(issues: Iterable[Issue], campaign: Campaign | None) -> list[Issue]:
    """Blind form of issues produced elsewhere (fill, publication)."""
    sink = _Sink(campaign, True)
    for i in issues:
        sink.add(i.level, i.code, i.message, i.scene, i.ref)
    return sink.issues


def _dead_dialogue_nodes(campaign: Campaign, maps: dict[str, MapDef], catalog: Catalog, sink: "_Sink") -> None:
    """A node no option leads to is never shown: its answers (and what they give or set) are lost."""
    refs = {p.ref for s in campaign.scenes for p in s.placements}
    for s in campaign.scenes:
        m = maps.get(map_key(s.map_id, s.map_version))
        refs |= {o.ref for o in (m.objects if m else [])}
    seen: set[str] = set()
    for ref in sorted(refs):
        npc = catalog.defs.get(ref)
        for dl in getattr(npc, "dialogues", []) if isinstance(npc, NpcDef) else []:
            dd = catalog.defs.get(dl)
            if not isinstance(dd, DialogueDef) or dl in seen:
                continue
            seen.add(dl)
            live = {n.id for n in live_nodes(dd)}
            for n in dd.nodes:
                if n.id not in live:
                    sink.add("warning", "dialogue_node_unreachable",
                             f"dialogue '{dd.name}': node '{n.id}' is never reached from the start — its answers "
                             "cannot be chosen", None, dl)
            lines = opening_lines(dd) if dd.starts else []

            def gives(o) -> set[tuple]:
                return {(op.op, getattr(op, "item", None), getattr(op, "group", None), getattr(op, "quest", None))
                        for op in o.ops if op.op in ("give_item", "start_quest")}
            for i, (c, nodes) in enumerate(lines[:-1]):     # the search takes a gain as soon as it can: the author is told
                shut = frozenset().union(*(x for _, x in lines[i + 1:])) - nodes
                still = set().union(*(gives(o) for n in dd.nodes if n.id in nodes for o in n.options))
                lost = sorted(o.id for n in dd.nodes if n.id in shut for o in n.options if gives(o) - still)
                if c is not None and lasting(c) and lost:
                    sink.add("warning", "dialogue_line_shuts_gain",
                             f"dialogue '{dd.name}': once its opening line '{dd.starts[i].node}' holds, the answers "
                             f"{', '.join(lost)} can no longer be chosen — what they give is lost if not taken before", None, dl)


def validate_campaign(campaign: Campaign, maps: dict[str, MapDef], catalog: Catalog,
                      ruleset: rules_mod.Ruleset | None = None, *, blind: bool = False, published: bool = True,
                      max_states: int = MAX_STATES) -> list[Issue]:
    """Full pre-publication validation. ``maps`` is keyed "<map id>@<version>"."""
    sink = _Sink(campaign, blind)
    rs = ruleset
    if rs is None:
        try:
            rs = rules_mod.load(campaign.ruleset)
        except (KeyError, ValueError) as e:
            sink.add("error", "ruleset_unknown", f"ruleset '{campaign.ruleset}' cannot be loaded: {e}")
            rs = rules_mod.BUILTIN
    runnable = _structure(campaign, maps, catalog, rs, sink, published)
    _dead_dialogue_nodes(campaign, maps, catalog, sink)
    _out_of_reach_enemies(campaign, maps, catalog, rs, sink)    # F08: per scene, needs no reachability search
    if runnable:
        _reachability(campaign, maps, catalog, rs, sink, max_states)
    else:
        sink.add("warning", "analysis_skipped", "reachability was not analysed because of structural errors")
    return sink.issues


def validate_campaign_data(data: dict, maps: dict[str, MapDef], catalog: Catalog, **kw) -> list[Issue]:
    """Schema check of raw JSON first (a broken draft yields ERROR issues instead of an exception)."""
    try:
        c = Campaign.model_validate(data)
    except ValidationError as e:
        return [Issue(level="error", code="schema", message=f"{'.'.join(map(str, err['loc']))}: {err['msg']}")
                for err in e.errors()[:50]]
    return validate_campaign(c, maps, catalog, **kw)
