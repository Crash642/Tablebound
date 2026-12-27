"""E1 (0.3.3): can the party still reach an ending from where it stands NOW?

``quests._ending_reachable`` answers for the whole world at once: an item counts as obtainable wherever it lies. A
spare key left behind a one-way passage, or inside a chest nobody can open, therefore allowed the GM to fail the quest
that was its last real source — and both exits stayed shut for good. This module walks instead:

* a PLACE is a scene and an area of its map the party can walk (objects that nobody can get out of the way are walls —
  the rule of E2, ``app.game.reach``); passages lead from place to place when their condition can be met;
* inside a set of places the party can go round and come back, nothing is lost by taking everything first: what lies
  there and can be reached and opened, the gifts of actions, answers, triggers and events, the rewards of quests that
  can be completed there. It is collected until nothing new comes (a cycle never keeps itself alive);
* a passage without a way back is a choice: the search continues from its far side with what is already known, for
  each of them. Knowledge only grows, so every such order is looked at once;
* fights, checks, characteristics, real-world challenges and random events count as possible: the game master is not
  overruled on a fact that is not decided yet.

The answer is True (a way exists), False (proved: there is none) or None (the search stopped at its limit — an open
question, never reported as a proof).
"""

from __future__ import annotations

import itertools
import weakref
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Iterable

from app.game import reach
from app.game.catalog import FLAG_OPS, Condition, DialogueDef, EncounterDef, GroupDef, NpcDef, QuestDef, WorldObjectDef
from app.game.state import ObjectState

if TYPE_CHECKING:
    from app.game.engine import EngineContext
    from app.game.state import Playthrough

Cell = tuple[int, int]
Place = tuple[str, Cell]                # (scene, the first cell of a walkable area; NOWHERE on a scene without a grid)
NOWHERE: Cell = (-1, -1)

MAX_STEPS = 600                         # places looked at in one question; past it the answer is «not known»
ITEM_KINDS = ("item", "consumable", "weapon", "gear", "tool")


@dataclass(frozen=True)
class _Ops:
    """What a list of ops can bring about."""
    flags: frozenset[str]
    items: frozenset[str]
    quests: frozenset[str]
    foes: frozenset[str]                # definitions an encounter can put on the map


@dataclass
class _Scene:
    id: str
    map: Any
    terminal: bool
    placements: list[Any]
    triggers: list[tuple[Any, _Ops]]
    regions: dict[str, frozenset[Cell]]
    areas: dict[frozenset[Cell], dict[Cell, Cell]] = field(default_factory=dict)    # walls -> cell -> its area


@dataclass
class _World:
    """What never changes while a campaign version is played (one per loaded version)."""
    serial: int
    scenes: dict[str, _Scene]
    settable: frozenset[str]            # flags only the sources judged here set (a trap may set one anywhere)
    cleared: frozenset[str]             # flags some op takes back
    anywhere: _Ops                      # what may come in any place: events, traps, abilities, things that are used
    rewards: dict[str, _Ops]
    awaited: frozenset[str]             # quests that give something or that something waits for
    loose_talks: list[tuple[Condition, _Ops, "_Ways"]]  # answers of dialogues tied to no placed NPC
    # NPC definition -> (dialogue, answer, condition, ops, the opening lines that lead to it)
    talks: dict[str, list[tuple[str, str, Condition, _Ops, "_Ways"]]]
    recalled: frozenset[str]            # NPC placements an op can bring back to talk
    spawned: frozenset[str]             # definitions any encounter op can put on a map
    object_ops: dict[str, list[_Ops]]   # world object definition -> per interaction


# The opening lines a conversation comes to an answer from: (the condition of the line, None = the usual first one; the
# conditions of the lines that go before it and shut it while they hold).
_Ways = tuple[tuple[Condition | None, tuple[Condition, ...]], ...]


@dataclass(frozen=True)
class _Known:
    items: frozenset[str]
    flags: frozenset[str]
    done: frozenset[str]
    started: frozenset[str]


_SERIAL = itertools.count(1)
_WORLDS: dict[int, tuple[Any, _World]] = {}
_ANSWERS: "OrderedDict[tuple, bool | None]" = OrderedDict()


def _ops(ctx: "EngineContext", ops: Iterable[Any]) -> _Ops:
    cat = ctx.catalog
    ops = list(ops)
    foes: set[str] = set()
    for op in ops:
        enc = cat.defs.get(op.encounter) if op.op == "spawn_encounter" else None
        if isinstance(enc, EncounterDef):
            foes |= {m.ref for m in enc.members}
    return _Ops(frozenset(op.flag for op in ops if op.op in FLAG_OPS and op.value), frozenset(reach.gifts(cat, ops)),
                frozenset(op.quest for op in ops if op.op == "start_quest"), frozenset(foes))


def _conditions(ctx: "EngineContext") -> Iterable[Condition]:
    camp = ctx.version.campaign
    yield from (t.condition for t in camp.transitions)
    yield from (t.condition for sc in camp.scenes for t in sc.triggers)
    for d in ctx.catalog.defs.values():
        if isinstance(d, WorldObjectDef):
            yield from (it.condition for it in d.interactions)
        elif isinstance(d, DialogueDef):
            yield from (s.condition for s in d.starts)
            yield from (o.condition for n in d.nodes for o in n.options)


def _openings(d: DialogueDef) -> dict[str, _Ways]:
    """Node -> the opening lines it is reached from (a node nothing leads to is never shown)."""
    by = {n.id: n for n in d.nodes}
    before = tuple(s.condition for s in d.starts)
    out: dict[str, list[tuple[Condition | None, tuple[Condition, ...]]]] = {}
    for i, (way, first) in enumerate([*((s.condition, s.node) for s in d.starts), (None, d.start)]):
        seen, todo = set(), [first]
        while todo:
            nid = todo.pop()
            if nid in seen or nid not in by:
                continue
            seen.add(nid)
            out.setdefault(nid, []).append((way, before[:i]))
            todo += [x for o in by[nid].options for x in (o.next, o.fail_next) if x]
    return {nid: tuple(ways) for nid, ways in out.items()}


def _world(ctx: "EngineContext") -> _World:
    v = ctx.version
    kept = _WORLDS.get(id(v))
    if kept is not None and kept[0]() is v:
        return kept[1]
    cat, camp = ctx.catalog, v.campaign
    judged: list[Any] = []              # ops of the sources this module judges place by place
    free: list[Any] = []                # ops that may run in any place
    talks: dict[str, list[tuple[str, str, Condition, _Ops, _Ways]]] = {}
    in_encounters = {m.ref for d in cat.defs.values() if isinstance(d, EncounterDef) for m in d.members}
    scenes: dict[str, _Scene] = {}
    placed: set[str] = set()
    for sc in camp.scenes:
        m = v.maps.get(f"{sc.map_id}@{sc.map_version}")
        pls = list(m.objects if m else []) + list(sc.placements)
        placed |= {p.ref for p in pls}
        for t in sc.triggers:
            judged += t.ops
        scenes[sc.id] = _Scene(sc.id, m if m is not None and m.grid is not None else None,
                               sc.role == "terminal" or sc.outcome is not None, pls,
                               [(t, _ops(ctx, t.ops)) for t in sc.triggers],
                               {r.id: frozenset(c for rect in r.rects for c in rect.cells()) for r in (m.regions if m else [])})
    object_ops: dict[str, list[_Ops]] = {}
    rewards: dict[str, _Ops] = {}
    own: dict[str, list[tuple[str, str, Condition, _Ops, _Ways]]] = {}
    for d in cat.defs.values():
        if isinstance(d, WorldObjectDef):
            object_ops[d.id] = [_ops(ctx, it.ops) for it in d.interactions]
            judged += [op for it in d.interactions for op in it.ops]
            free += d.trap
        elif isinstance(d, DialogueDef):
            ways = _openings(d)
            own[d.id] = [(d.id, o.id, o.condition, _ops(ctx, [*o.ops, *o.fail_ops]), ways.get(n.id, ()))
                         for n in d.nodes for o in n.options]
            judged += [op for n in d.nodes for o in n.options for op in (*o.ops, *o.fail_ops)]
        elif isinstance(d, QuestDef):
            judged += d.rewards
            rewards[d.id] = _ops(ctx, d.rewards)
        else:                                             # events, consumables, abilities
            free += [*(getattr(d, "ops", None) or []), *(getattr(d, "risk", None) or [])]
    every, anywhere = [*judged, *free], _ops(ctx, free)
    awaited = {q for q, d in cat.defs.items() if isinstance(d, QuestDef) and d.rewards}
    awaited |= {d.objective.target for d in cat.defs.values() if isinstance(d, QuestDef)
                and d.objective.type == "quest" and d.objective.target}
    for c in _conditions(ctx):
        awaited |= {q for q in (c.quest_done, c.quest_active) if q}
    tied: set[str] = set()                                # dialogues only a placed NPC can hold
    wandering: set[str] = set()
    for d in cat.defs.values():
        if isinstance(d, NpcDef):
            talks[d.id] = [x for did in d.dialogues for x in own.get(did, [])]
            (wandering if d.id in in_encounters else tied if d.id in placed else set()).update(d.dialogues)
    from app.game.dialogue import universal_dialogues
    tied -= wandering | set(universal_dialogues(cat))     # small talk any NPC may start: tied to no place
    w = _World(serial=next(_SERIAL), scenes=scenes,
               settable=_ops(ctx, judged).flags - anywhere.flags,
               cleared=frozenset(op.flag for op in every if op.op == "set_flag" and not op.value),
               anywhere=anywhere, rewards=rewards, awaited=frozenset(awaited),
               loose_talks=[(c, o, ways) for did, xs in own.items() if did not in tied for _, _, c, o, ways in xs],
               talks=talks,
               recalled=frozenset(op.npc for op in every if op.op == "npc_state" and op.state == "active"),
               spawned=_ops(ctx, every).foes, object_ops=object_ops)
    _WORLDS[id(v)] = (weakref.ref(v, lambda _r, k=id(v): _WORLDS.pop(k, None)), w)
    return w


def _areas(sc: _Scene, adj: str, walls: frozenset[Cell]) -> dict[Cell, Cell]:
    """Every free cell of a map -> the first cell of its walkable area, with ``walls`` in the way for good. (Walls
    only ever fall during a search: a cell that named an area keeps lying in the larger one.)"""
    kept = sc.areas.get(walls)
    if kept is not None:
        return kept
    m = sc.map
    out: dict[Cell, Cell] = {}
    for y in range(m.grid.rows):
        for x in range(m.grid.cols):
            if (x, y) in out or m.blocked[y][x] == "#" or (x, y) in walls:
                continue
            out.update(dict.fromkeys(reach.flood(m.grid.cols, m.grid.rows, m.blocked, adj, [(x, y)],
                                                 walls.__contains__), (x, y)))
    if len(sc.areas) > 32:
        sc.areas.clear()
    sc.areas[walls] = out
    return out


class _Search:
    def __init__(self, pt: "Playthrough", ctx: "EngineContext", lost: Iterable[str]):
        self.pt, self.ctx, self.cat, self.w = pt, ctx, ctx.catalog, _world(ctx)
        self.adj = ctx.ruleset.combat.adjacent
        self.heroes = [h for h in pt.hero_chars() if h.alive]
        self.status = {qid: q.get("status") for qid, q in pt.quests.items()}
        self.blocked = {q for q, st in self.status.items() if st in ("failed", "abandoned")} | set(lost)
        self.fired = (pt.world.get("triggers") or {}).get("fired") or {}
        self.granted = set((pt.world.get("dialogue") or {}).get("granted") or [])
        self.quests = {q: d for q, d in self.cat.defs.items() if isinstance(d, QuestDef) and q not in self.blocked}
        self.objects: dict[str, list[ObjectState]] = {}
        self.people: dict[str, list[tuple[str, str]]] = {}      # scene -> (placement, NPC definition) that can talk
        self.foes: dict[str, set[str]] = {}                     # scene -> what can be defeated there (refs, placements)
        for sc in self.w.scenes.values():
            self._populate(sc)
        self.steps = 0

    def _populate(self, sc: _Scene) -> None:
        """Objects and characters of a scene: as they are now where the party has been, as placed elsewhere."""
        live = self.pt.scenes.get(sc.id)
        people, foes = self.people.setdefault(sc.id, []), self.foes.setdefault(sc.id, set())
        states = self.pt.world.get("npc") or {}
        if live is not None and live.entered:
            self.objects[sc.id] = [o for o in live.objects.values() if not o.removed]
        else:
            objs = []
            for p in sc.placements:
                d = self.cat.defs.get(p.ref)
                cell = {"x": p.cell.x, "y": p.cell.y} if p.cell else {}
                if isinstance(d, WorldObjectDef):
                    objs.append(ObjectState(id=p.id, ref=p.ref, kind="world_object", state=p.state or d.initial_state,
                                            contents=list(p.contents), open_group=p.open_group, hidden=p.hidden, **cell))
                elif d is not None and d.kind in ITEM_KINDS:
                    objs.append(ObjectState(id=p.id, ref=p.ref, kind="loose", hidden=p.hidden, **cell))
            self.objects[sc.id] = objs
        for p in sc.placements:
            d = self.cat.defs.get(p.ref)
            if isinstance(d, NpcDef):
                cid = f"{sc.id}.{p.id}"
                ch = self.pt.characters.get(cid)
                if ch is not None and not ch.alive:
                    continue
                if (states.get(cid) or {}).get("state", "active") == "active" or p.id in self.w.recalled:
                    people.append((p.id, p.ref))
            if live is None or not live.entered:
                foes.add(p.id)
                foes |= {m.ref for m in d.members} if isinstance(d, EncounterDef) else {p.ref}
        for c in self.pt.characters.values():
            if c.side != "hero" and c.alive and c.pos.scene == sc.id:
                foes |= {c.ref, c.placement or c.id}

    # -------------------------------------------------------------- what can hold

    def _members(self, gid: str | None) -> list[str]:
        return self.cat.group_members(gid) if gid and isinstance(self.cat.defs.get(gid), GroupDef) else []

    def cond(self, c: Condition, k: _Known) -> bool:
        """Can the condition come true with what is known? A flag nothing ever sets stays the GM's business (F01)."""
        for f in ([c.flag] if c.flag else []) + c.flags_all:
            if f not in k.flags and f in self.w.settable:
                return False
        for f in ([c.flag_absent] if c.flag_absent else []) + c.flags_none:
            if self.pt.flags.get(f) and f not in self.w.cleared:
                return False
        if c.quest_done and c.quest_done not in k.done:
            return False
        if c.quest_active and (c.quest_active in self.blocked or self.status.get(c.quest_active) == "done"
                               or (c.quest_active in self.quests and c.quest_active not in k.started)):
            return False
        if c.has_item and c.has_item not in k.items:
            return False
        return not c.has_item_in_group or any(m in k.items for m in self._members(c.has_item_in_group))

    def _settled(self, c: Condition) -> bool:
        """Does the condition hold already and for good (a finished quest, a flag nothing takes back)?"""
        if c.has_item or c.has_item_in_group or c.stat_at_least or c.quest_active or c.flag_absent or c.flags_none:
            return False
        return (not c.quest_done or self.status.get(c.quest_done) == "done") and all(
            self.pt.flags.get(f) and f not in self.w.cleared for f in ([c.flag] if c.flag else []) + c.flags_all)

    def heard(self, ways: _Ways, k: _Known) -> bool:
        """Can a conversation still come to an answer: by an opening line that may open and is not shut for good?"""
        return any((c is None or self.cond(c, k)) and not any(self._settled(x) for x in before) for c, before in ways)

    def _can(self, o: ObjectState, d: WorldObjectDef, k: _Known):
        from app.game.engine import _group_for
        return lambda it: (self.cond(it.condition, k) and reach.interaction_possible(
            it, k.items, self.cat, _group_for(o, d, it), bool(it.ops) and d.interactions.index(it) in o.used_ops))

    # -------------------------------------------------------------- where the party can go

    def walls(self, sid: str, k: _Known) -> frozenset[Cell]:
        out = set()
        for o in self.objects[sid]:
            d = self.cat.defs.get(o.ref)
            if o.x is not None and o.y is not None and isinstance(d, WorldObjectDef) and any(d.blocks_movement.values()) \
                    and not reach.may_stop_blocking(d, o.state, self._can(o, d, k)):
                out.add((o.x, o.y))
        return frozenset(out)

    def _beside(self, c: Cell) -> list[Cell]:
        return [c] + [(c[0] + dx, c[1] + dy) for dx, dy in reach._steps(self.adj)]

    def _at(self, sid: str, point: str, maps: dict[str, dict[Cell, Cell]]) -> set[Place]:
        """The places from which a map point can be used (or where the party lands on it)."""
        sc = self.w.scenes[sid]
        if sc.map is None:
            return {(sid, NOWHERE)}
        p = next((p for p in sc.map.points if p.id == point), None)
        if p is None or p.cell is None:
            return {(sid, a) for a in set(maps[sid].values())}
        return self._around(sid, (p.cell.x, p.cell.y), maps)

    def _around(self, sid: str, c: Cell, maps: dict[str, dict[Cell, Cell]]) -> set[Place]:
        """The area a cell lies in; of a cell inside a wall or a shut door — the areas next to it."""
        area = maps[sid]
        return {(sid, area[n]) for n in ([c] if c in area else self._beside(c)) if n in area}

    def _layout(self, k: _Known) -> tuple[dict[str, dict[Cell, Cell]], dict[Place, set[Place]]]:
        maps = {sid: _areas(sc, self.adj, self.walls(sid, k)) for sid, sc in self.w.scenes.items() if sc.map is not None}
        roads: dict[Place, set[Place]] = {}
        for t in self.ctx.version.campaign.transitions:
            if t.from_scene not in self.w.scenes or t.to_scene not in self.w.scenes or not self.cond(t.condition, k):
                continue
            ends = [((t.from_scene, t.from_point), (t.to_scene, t.to_point))]
            if t.two_way:
                ends.append((ends[0][1], ends[0][0]))
            for (a, ap), (b, bp) in ends:
                for src in self._at(a, ap, maps):
                    roads.setdefault(src, set()).update(self._at(b, bp, maps))
        return maps, roads

    # -------------------------------------------------------------- what can be had there

    def _take(self, places: set[Place], maps: dict[str, dict[Cell, Cell]], k: _Known) -> _Known:
        """Everything the party can come to have, know or finish while it stays among these places."""
        here: dict[str, set[Cell]] = {}
        for sid, n in places:
            here.setdefault(sid, set()).add(n)
        items, flags, done, started = set(k.items), set(k.flags), set(k.done), set(k.started)

        def give(o: _Ops) -> None:
            items.update(o.items)
            flags.update(o.flags)
            started.update(o.quests)

        give(self.w.anywhere)
        for c, o, ways in self.w.loose_talks:
            if self.cond(c, k) and self.heard(ways, k):
                give(o)
        things: set[str] = set()                    # refs and placements somebody can act on here
        for sid, mine in here.items():
            sc, area = self.w.scenes[sid], maps.get(sid)
            for t, o in sc.triggers:
                if not (t.once and self.fired.get(f"{sid}:{t.id}")) and self.cond(t.condition, k):
                    give(o)
            for o in self.objects[sid]:
                if area is not None and o.x is not None and not any(
                        area.get(c) in mine for c in self._beside((o.x, o.y))):     # type: ignore[arg-type]
                    continue
                things |= {o.id, o.ref}
                d = self.cat.defs.get(o.ref)
                if not isinstance(d, WorldObjectDef):
                    items.add(o.ref)
                    continue
                if d.portable:
                    items.add(o.ref)
                states, doable = reach.outlook(d, o.state, self._can(o, d, k))
                if o.contents and reach.contents_open(d, o.opened, states, doable):
                    items.update(o.contents)
                for i in doable:
                    if i not in o.used_ops:
                        give(self.w.object_ops[d.id][i])
            for pid, ref in self.people[sid]:
                for did, oid, c, o, ways in self.w.talks.get(ref, []):
                    if f"{sid}.{pid}|{did}|{oid}" not in self.granted and self.cond(c, k) and self.heard(ways, k):
                        give(o)
        for qid, d in self.quests.items():
            if qid not in done and qid in k.started and self._feasible(d, here, maps, things, k):
                done.add(qid)
                give(self.w.rewards[qid])
        return _Known(frozenset(items), frozenset(flags), frozenset(done), frozenset(started))

    def _feasible(self, d: QuestDef, here: dict[str, set[Cell]], maps: dict[str, dict[Cell, Cell]],
                  things: set[str], k: _Known) -> bool:
        """Can this task be completed among these places? What cannot be judged counts as possible."""
        o = d.objective
        wanted = ({o.target} if o.target else set()) | set(self._members(o.group))
        if o.type == "flag":
            return bool(o.flag) and (o.flag in k.flags or o.flag not in self.w.settable)
        if o.type == "quest":
            return bool(o.target) and o.target in k.done
        if o.type in ("collect", "deliver", "use_item") and wanted and not wanted & k.items:
            return False
        if o.type in ("visit", "deliver") and o.area:
            people = {pid for sid in here for pid, _ in self.people[sid]}
            known = o.area in self.w.scenes or any(o.area in s.regions for s in self.w.scenes.values()) or any(
                o.area == p.id for s in self.w.scenes.values() for p in s.placements)
            return not known or o.area in here or o.area in people or any(
                o.area in self.w.scenes[sid].regions and (sid not in maps or any(
                    maps[sid].get(c) in mine for c in self.w.scenes[sid].regions[o.area])) for sid, mine in here.items())
        if o.type == "interact":
            return not wanted or bool(wanted & things)
        if o.type == "defeat":
            return not wanted or bool(wanted & self.w.spawned) or any(wanted & self.foes[sid] for sid in here)
        if o.type == "dialogue" and o.target:
            tied = {ref for ref, xs in self.w.talks.items() if any(x[0] == o.target for x in xs)}
            return not tied or any(ref in tied for sid in here for _, ref in self.people[sid]) or bool(tied & self.w.spawned)
        return True

    # -------------------------------------------------------------- the walk

    def answer(self) -> bool | None:
        pt = self.pt
        if pt.scene not in self.w.scenes or not self.heroes:
            return None
        inv = {x for h in self.heroes for x in [*h.inventory, *[v for v in h.equipped.values() if v]]}
        start = _Known(frozenset(inv), frozenset(f for f, on in pt.flags.items() if on),
                       frozenset(q for q, st in self.status.items() if st == "done"),
                       frozenset(self.status) | frozenset(
                           q for q, d in self.quests.items() if d.activation == "initial"))
        return self._walk(None, start, set())

    def _walk(self, at: Place | None, k: _Known, seen: set[tuple[frozenset[Place], _Known]]) -> bool | None:
        while True:
            self.steps += 1
            if self.steps > MAX_STEPS:
                return None
            maps, roads = self._layout(k)
            froms = self._standing(maps) if at is None else {at if at[1] == NOWHERE else (at[0], maps[at[0]][at[1]])}
            ahead = _reached(froms, roads)
            if any(self.w.scenes[sid].terminal for sid, _ in ahead):
                return True
            back: dict[Place, set[Place]] = {}
            for a, bs in roads.items():
                for b in bs:
                    back.setdefault(b, set()).add(a)
            round_trip = ahead & _reached(froms, back)
            grown = self._take(round_trip, maps, k)
            if grown == k:
                break
            k = grown
        key = (frozenset(round_trip), k)
        if key in seen:
            return False
        seen.add(key)
        unsure = False
        for nxt in sorted({b for a in round_trip for b in roads.get(a, ())} - round_trip):
            got = self._walk(nxt, k, seen)
            if got:
                return True
            unsure = unsure or got is None
        return None if unsure else False

    def _standing(self, maps: dict[str, dict[Cell, Cell]]) -> set[Place]:
        sid = self.pt.scene or ""
        if sid not in maps:
            return {(sid, NOWHERE)}
        out: set[Place] = set()
        for h in self.heroes:
            c = h.pos.cell()
            if h.pos.scene == sid and c is not None:
                out |= self._around(sid, c, maps)
        return out or {(sid, a) for a in set(maps[sid].values())}


def _reached(froms: set[Place], roads: dict[Place, set[Place]]) -> set[Place]:
    seen, todo = set(froms), list(froms)
    while todo:
        for b in roads.get(todo.pop(), ()):
            if b not in seen:
                seen.add(b)
                todo.append(b)
    return seen


def _signature(pt: "Playthrough", world: _World) -> tuple:
    """Everything the answer depends on, so one state is judged once for all quests, viewers and repeated views."""
    heroes = [h for h in pt.hero_chars() if h.alive]
    return (world.serial, pt.scene, frozenset(f for f, on in pt.flags.items() if on),
            frozenset((q, x.get("status")) for q, x in pt.quests.items()),
            frozenset(x for h in heroes for x in [*h.inventory, *[v for v in h.equipped.values() if v]]),
            tuple((h.pos.scene, h.pos.x, h.pos.y) for h in heroes),
            frozenset((pt.world.get("triggers") or {}).get("fired") or {}),
            frozenset((pt.world.get("dialogue") or {}).get("granted") or []),
            frozenset((n, x.get("state")) for n, x in (pt.world.get("npc") or {}).items()),
            tuple((sid, o.id, o.state, o.opened, o.removed, tuple(o.contents), tuple(o.used_ops))
                  for sid, ss in pt.scenes.items() if ss.entered for o in ss.objects.values()),
            frozenset((c.id, c.pos.scene) for c in pt.characters.values() if c.side != "hero" and c.alive))


def ending_ahead(pt: "Playthrough", ctx: "EngineContext", lost: Iterable[str] = ()) -> bool | None:
    """True — some ending can still be reached from here without the ``lost`` quests; False — proved that none can;
    None — not decided (the search stopped at ``MAX_STEPS``)."""
    world = _world(ctx)
    lost = frozenset(lost) & world.awaited           # losing a task nothing depends on changes no answer
    key = (_signature(pt, world), lost)
    if key in _ANSWERS:
        _ANSWERS.move_to_end(key)
        return _ANSWERS[key]
    out = _Search(pt, ctx, lost).answer()
    _ANSWERS[key] = out
    while len(_ANSWERS) > 512:
        _ANSWERS.popitem(last=False)
    return out
