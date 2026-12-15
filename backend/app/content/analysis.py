"""Structural and bounded state analysis of a compiled G1 scenario + a control playthrough (N4).

What is checked, and what is NOT (stated in every report so nobody reads more into it):

1. Graph (edges = goto targets of every choice branch): nodes unreachable from the start even if
   every condition held; no ending reachable at all.
2. Bounded abstract state search that mirrors app.adventure.engine. A state is
   (node, flags, party items, spent once-choices, nodes whose stateful on_enter already ran,
   checkpoint, hit points of every hero). Only flags and items that some condition reads are kept
   (the others cannot change what is available: exact projection); consumable items are kept when
   hit points are tracked, because using one heals. If the scenario can deal damage, two models:
     a) `exact_hp`: hit points tracked exactly (tried first, within EXACT_HP_MAX_STATES);
     b) `defeat_overapprox` (only if a) does not fit): hit points not tracked, every damage may
        defeat the party. A superset of the engine's moves: it can flag a scenario that is safe only
        thanks to high HP (false positive) and, in contrived cases, treat a defeat as an escape the
        real HP would not allow yet. Black Tower is checked this way.
   The report says which model gave the verdict (`hp_model`). Modelled like the engine:
     - conditions: an item counts if ANY hero holds it;
     - both outcomes of every check (6+6 always succeeds, 1+1 always fails in G1: exact);
     - damage/heal to the acting hero (every able hero is tried as the actor), to all, or to one hero;
     - on_enter flag/give/take/damage/heal run on the first visit only;
     - rest nodes: checkpoint, full heal on entering (not when waking up after a defeat);
     - a consumable may be used by the party at any moment, on any hero (adv.use removes it);
     - defeat (nobody able after an action): the goto is skipped, recovery puts the party at the
       checkpoint with half HP (rounded up), keeping flags, items and spent once-choices
       (engine.recover). This is how once-choices + defeat can soft-lock a scenario.
   Finds:
     - `no_ending`: no ending reachable from the start state;
     - `unreachable_node`: a node never entered in any reachable state (e.g. a door whose key is
       only given behind it);
     - `soft_lock`: a reachable state from which no ending is reachable any more (players can be
       stuck through choices, bad luck, using up an item, or a defeat);
     - `analysis_incomplete`: the search hit MAX_STATES; nothing is claimed and publication is refused.
   NOT modelled: turn order (free mode is assumed; in on_enter "actor" means the first able hero),
   map positions, give between heroes (conditions are party-wide), text.
3. Control playthrough: the shortest abstract path to an ending that never passes through a defeat
   is replayed on the REAL engine (same functions the server calls) with forced dice and the planned
   actor; any engine refusal becomes a failed control (no exception escapes). Success means one
   concrete way through on the current engine, not that every way works.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from app.adventure import engine
from app.adventure.scenario import EFlag, EGive, EGoto, EHp, ETake, Scenario
from app.library.manifest import Problem

MAX_STATES = 200_000  # Black Tower (defeat_overapprox): 69 856 states
EXACT_HP_MAX_STATES = 60_000  # exact-hp tier budget; beyond it the over-approximation decides


@dataclass(frozen=True)
class AState:
    node: str
    flags: frozenset  # (name, value), condition-relevant only
    items: frozenset  # item ids held by the party, relevant only
    used: frozenset  # "node/choice" keys of spent once-choices
    entered: frozenset = frozenset()  # nodes with a stateful on_enter that already ran
    checkpoint: str = ""
    hp: tuple = ()  # per hero in scenario order; () when the scenario cannot deal damage


def _damages(scn: Scenario) -> bool:
    effects = [e for n in scn.nodes for e in n.on_enter] + \
              [e for n in scn.nodes for c in n.choices for _, eff in c.branches() for e in eff]
    return any(isinstance(e, EHp) and e.do == "damage" for e in effects)


class _Rel:
    """Per-scenario facts the search needs (one per model), computed once."""

    _cache: dict[tuple[int, bool], tuple[Scenario, "_Rel"]] = {}

    def __init__(self, scn: Scenario, exact: bool):
        conds = [r for n in scn.nodes for c in n.choices for r in c.requires]
        dmg = _damages(scn)
        self.track_hp = dmg and exact  # exact hit points
        self.over = dmg and not exact  # any damage may defeat
        self.flags = {c.flag or c.no_flag for c in conds if (c.flag or c.no_flag)}
        self.items = {c.item or c.no_item for c in conds if (c.item or c.no_item)}
        if self.track_hp:
            self.items |= {i.id for i in scn.items if i.kind == "consumable" and i.heal}
        self.heroes = [h.id for h in scn.heroes]
        self.max = tuple(h.hp for h in scn.heroes)

    @classmethod
    def of(cls, scn: Scenario, exact: bool = True) -> "_Rel":
        hit = cls._cache.get((id(scn), exact))
        if hit is None or hit[0] is not scn:
            if len(cls._cache) > 64:
                cls._cache.clear()
            hit = cls._cache[(id(scn), exact)] = (scn, cls(scn, exact))
        return hit[1]


def _cond(st: AState, c) -> bool:
    flags = dict(st.flags)
    if c.flag is not None:
        return flags.get(c.flag) == c.equals
    if c.no_flag is not None:
        return not flags.get(c.no_flag)
    if c.item is not None:
        return c.item in st.items
    return (c.no_item or "") not in st.items


class _W:
    """Mutable working copy of a state while effects run."""

    def __init__(self, st: AState):
        self.node, self.flags, self.items = st.node, dict(st.flags), set(st.items)
        self.used, self.entered, self.checkpoint, self.hp = st.used, set(st.entered), st.checkpoint, list(st.hp)
        self.hurt = False

    def freeze(self) -> AState:
        return AState(self.node, frozenset(self.flags.items()), frozenset(self.items), self.used,
                      frozenset(self.entered), self.checkpoint, tuple(self.hp))


def _run(rel: _Rel, w: _W, effects, actor: int) -> str | None:
    """engine._run on the abstract state; returns the goto target. Sets w.hurt on any damage."""
    for e in effects:
        if isinstance(e, EFlag):
            if e.name in rel.flags:
                w.flags[e.name] = e.value
        elif isinstance(e, EGive):
            if e.item in rel.items:
                w.items.add(e.item)
        elif isinstance(e, ETake):
            w.items.discard(e.item)
        elif isinstance(e, EHp):
            if e.do == "damage":
                w.hurt = True
            if not rel.track_hp:
                continue
            idx = range(len(w.hp)) if e.to == "all" else [actor if e.to == "actor" else rel.heroes.index(e.to)]
            for i in idx:
                w.hp[i] = max(0, w.hp[i] - e.amount) if e.do == "damage" else min(rel.max[i], w.hp[i] + e.amount)
        elif isinstance(e, EGoto):
            return e.node
    return None


def _stateful(rel: _Rel, node) -> bool:
    return any((isinstance(e, EFlag) and e.name in rel.flags) or (isinstance(e, (EGive, ETake)) and e.item in rel.items)
               or (isinstance(e, EHp) and (rel.track_hp or (rel.over and e.do == "damage"))) for e in node.on_enter)


def _able(w: _W) -> list[int]:
    """Indexes of heroes who can act; [0] stands for "the party" when hit points are not tracked."""
    return [i for i, v in enumerate(w.hp) if v > 0] if w.hp else [0]


def _enter(scn: Scenario, rel: _Rel, w: _W, node_id: str, rest: bool = True) -> None:
    """engine._enter: on_enter once, checkpoint, full heal on a rest node."""
    node = scn.node[node_id]
    w.node = node_id
    if _stateful(rel, node) and node_id not in w.entered:
        w.entered.add(node_id)
        able = _able(w)
        _run(rel, w, node.on_enter, able[0] if able else 0)
    if node.rest:
        w.checkpoint = node_id
        if rest and w.hp:
            w.hp = list(rel.max)


def _after(scn: Scenario, rel: _Rel, w: _W) -> bool:
    """engine._after_action + engine.recover: True if the party was defeated (and woke up)."""
    if not w.hp or any(v > 0 for v in w.hp):
        return False
    if scn.node[w.node].ending is not None:  # an ending reached is final, even at 0 hp
        return False
    w.hp = [math.ceil(m / 2) for m in rel.max]
    _enter(scn, rel, w, w.checkpoint, rest=False)
    return True


def moves(scn: Scenario, st: AState, exact: bool = True) -> list[tuple[str, str, AState]]:
    """(step id, branch, next state) for every available choice, outcome, actor and item use.
    Step id: "<choice>@<hero>" or "use:<item>@<target hero>". Branch: "effects" | "success" |
    "failure" | "use", suffixed ":defeat" when the party is defeated and wakes up at the checkpoint."""
    n = scn.node[st.node]
    if n.ending is not None:
        return []
    rel = _Rel.of(scn, exact)
    able = [i for i, v in enumerate(st.hp) if v > 0] if st.hp else [0]
    out = []
    for c in n.choices:
        key = f"{n.id}/{c.id}"
        if c.once and key in st.used:
            continue
        if not all(_cond(st, r) for r in c.requires):
            continue
        for name, eff in c.branches():
            actor_matters = rel.track_hp and any(isinstance(e, EHp) and e.to == "actor" for e in eff)
            for a in (able if actor_matters else able[:1]):
                w = _W(st)
                if c.once:
                    w.used = st.used | {key}
                target = _run(rel, w, eff, a)
                if rel.over and w.hurt:  # this damage may have downed everybody: goto skipped, recovery
                    d = _W(w.freeze())
                    _enter(scn, rel, d, d.checkpoint, rest=False)
                    out.append((f"{c.id}@{rel.heroes[a]}", f"{name}:defeat", d.freeze()))
                if target is not None and _able(w):  # engine: no goto when nobody can act
                    w.hurt = False
                    _enter(scn, rel, w, target)
                    if rel.over and w.hurt and scn.node[w.node].ending is None:  # damage in on_enter
                        d = _W(w.freeze())
                        _enter(scn, rel, d, d.checkpoint, rest=False)
                        out.append((f"{c.id}@{rel.heroes[a]}", f"{name}:defeat", d.freeze()))
                defeated = _after(scn, rel, w)
                out.append((f"{c.id}@{rel.heroes[a]}", f"{name}:defeat" if defeated else name, w.freeze()))
    for i in sorted(st.items):  # using up a consumable (any able hero, on anyone)
        item = scn.item[i]
        if item.kind != "consumable":
            continue
        for t in (range(len(st.hp)) if st.hp else [0]):
            w = _W(st)
            w.items.discard(i)
            if w.hp:
                w.hp[t] = min(rel.max[t], w.hp[t] + (item.heal or 0))
            out.append((f"use:{i}@{rel.heroes[t]}", "use", w.freeze()))
    return out


def _initial(scn: Scenario, exact: bool = True) -> AState:
    rel = _Rel.of(scn, exact)
    w = _W(AState(scn.start, frozenset(), frozenset(i for h in scn.heroes for i in h.items if i in rel.items),
                  frozenset(), frozenset(), scn.start, rel.max if rel.track_hp else ()))
    _enter(scn, rel, w, scn.start)
    return w.freeze()


@dataclass
class Report:
    complete: bool = True
    states: int = 0
    graph_unreachable: list[str] = field(default_factory=list)
    unreachable: list[str] = field(default_factory=list)
    endings_reachable: list[str] = field(default_factory=list)
    soft_locks: list[dict[str, Any]] = field(default_factory=list)
    path: list[tuple[str, str, str]] = field(default_factory=list)  # (node, step, branch)
    hp_model: str = "none"  # none (no damage) | exact_hp | defeat_overapprox

    def as_dict(self) -> dict[str, Any]:
        return {"complete": self.complete, "states": self.states, "hp_model": self.hp_model, "graph_unreachable": self.graph_unreachable,
                "unreachable": self.unreachable, "endings_reachable": self.endings_reachable,
                "soft_locks": self.soft_locks[:10], "path": [list(p) for p in self.path],
                "limits": "graph + bounded state search over flags/items/once-choices/on_enter/checkpoint/hp; "
                          "both check outcomes; item use; defeat and recovery as in the engine "
                          "(exact hp, or every damage may defeat if exact does not fit); "
                          "turn order and positions not modelled; see app/content/analysis.py"}


def analyze(scn: Scenario, max_states: int = MAX_STATES) -> tuple[Report, list[Problem]]:
    if not _damages(scn):
        return _analyze(scn, max_states, True, "none")
    rep, probs = _analyze(scn, min(max_states, EXACT_HP_MAX_STATES), True, "exact_hp")
    if rep.complete:
        return rep, probs
    return _analyze(scn, max_states, False, "defeat_overapprox")


def _analyze(scn: Scenario, max_states: int, exact: bool, model: str) -> tuple[Report, list[Problem]]:
    rep = Report(hp_model=model)
    # 1. plain graph
    edges: dict[str, set[str]] = {n.id: set() for n in scn.nodes}
    for n in scn.nodes:
        for c in n.choices:
            for _, eff in c.branches():
                edges[n.id] |= {e.node for e in eff if isinstance(e, EGoto)}
    seen, q = {scn.start}, deque([scn.start])
    while q:
        for m in edges[q.popleft()] - seen:
            seen.add(m)
            q.append(m)
    rep.graph_unreachable = sorted(set(edges) - seen)
    # 2. bounded state search (forward), keeping reverse edges for the soft-lock check
    start = _initial(scn, exact)
    known: set[AState] = {start}
    rev: dict[AState, list[AState]] = {}
    q2 = deque([start])
    ends: list[AState] = []
    while q2:
        st = q2.popleft()
        if scn.node[st.node].ending is not None:
            ends.append(st)
            continue
        for _, _, nxt in moves(scn, st, exact):
            rev.setdefault(nxt, []).append(st)
            if nxt not in known:
                if len(known) >= max_states:
                    rep.complete = False
                    continue
                known.add(nxt)
                q2.append(nxt)
    rep.states = len(known)
    rep.unreachable = sorted({n.id for n in scn.nodes} - {s.node for s in known})
    rep.endings_reachable = sorted({s.node for s in ends})
    good = set(ends)  # states from which an ending is reachable (backward closure)
    q3 = deque(ends)
    while q3:
        for p in rev.get(q3.popleft(), []):
            if p not in good:
                good.add(p)
                q3.append(p)
    probs: list[Problem] = []
    if not ends:
        probs.append(Problem(path="nodes", code="no_ending", message="ни одна концовка не достижима из начала"))
    if rep.complete:
        for s in known:
            if s not in good:
                rep.soft_locks.append({"node": s.node, "flags": dict(s.flags), "items": sorted(s.items),
                                       "hp": list(s.hp)})
        locked_nodes = sorted({x["node"] for x in rep.soft_locks})
        for nid in locked_nodes[:10]:
            probs.append(Problem(path=f"nodes[{nid}]", code="soft_lock",
                                 message="отсюда при некоторых выборах/бросках концовка становится недостижимой"))
        for nid in rep.unreachable:
            probs.append(Problem(path=f"nodes[{nid}]", code="unreachable_node",
                                 message="узел недостижим ни при каких выборах и бросках"))
    else:  # nothing is claimed about an incomplete search
        probs.append(Problem(path="nodes", code="analysis_incomplete",
                             message=f"проверка не уложилась в {max_states} состояний; упростите сценарий"))
    if ends:
        rep.path = _plan_from(scn, start, max_states, exact)
    return rep, probs


def _abstract(scn: Scenario, st, exact: bool = False) -> AState:
    rel = _Rel.of(scn, exact)
    return AState(st.node_id, frozenset((k, v) for k, v in st.flags.items() if k in rel.flags),
                  frozenset(i for h in st.heroes.values() for i in h.items if i in rel.items),
                  frozenset(st.used), frozenset(v for v in st.visited if _stateful(rel, scn.node[v])), st.checkpoint,
                  tuple(st.heroes[h].hp for h in rel.heroes) if rel.track_hp else ())


def control_playthrough(scn: Scenario, max_steps: int = 400) -> dict[str, Any]:
    """Drive the real engine to an ending along planned paths, forcing dice per planned branch."""
    try:
        st, _ = engine.start(scn, "free")
    except engine.EngineError as e:
        return {"ok": False, "reason": f"движок отказал при старте: {e.code}", "steps": []}
    steps: list[dict[str, Any]] = []
    plan: deque = deque()
    for _ in range(max_steps):
        if st.status == "ended":
            return {"ok": True, "ending": st.ending, "steps": steps}
        if st.status == "defeated":
            engine.recover(scn, st)
            steps.append({"recover": True, "node": st.node_id})
            plan.clear()
            continue
        if not plan:
            plan = deque(_plan_from(scn, _abstract(scn, st), exact=False))
            if not plan:
                return {"ok": False, "reason": f"нет пути к концовке из узла {st.node_id}", "steps": steps}
        node, step, br = plan.popleft()
        if node != st.node_id:
            plan.clear()
            continue
        what, hero = step.rsplit("@", 1)
        try:
            if br == "use":
                item = what.split(":", 1)[1]
                user = next((h for h, hs in st.heroes.items() if item in hs.items and hs.hp > 0), None)
                if user is None:
                    return {"ok": False, "reason": f"некому использовать {item}", "steps": steps}
                engine.use_item(scn, st, user, item, hero)
            else:
                if st.heroes[hero].hp <= 0:
                    hero = next(h for h, hs in st.heroes.items() if hs.hp > 0)
                forced = [6, 6] if br == "success" else [1, 1]
                engine.choose(scn, st, what, hero, lambda label, mod: (list(forced), "control"))
        except engine.EngineError as e:
            return {"ok": False, "reason": f"движок отказал на {node}/{what}: {e.code}", "steps": steps}
        steps.append({"node": node, "choice": what, "branch": br, "hero": hero})
    return {"ok": False, "reason": "превышен лимит шагов", "steps": steps}


def _plan_from(scn: Scenario, start: AState, max_states: int = MAX_STATES,
               exact: bool = True) -> list[tuple[str, str, str]]:
    parent: dict[AState, tuple[AState, str, str] | None] = {start: None}
    q = deque([start])
    while q:
        s = q.popleft()
        if scn.node[s.node].ending is not None:
            path = []
            while parent[s] is not None:
                prev, step, br = parent[s]
                path.append((prev.node, step, br))
                s = prev
            return list(reversed(path))
        for step, br, nxt in moves(scn, s, exact):
            if br.endswith(":defeat"):  # never plan a defeat on purpose
                continue
            if nxt not in parent and len(parent) < max_states:
                parent[nxt] = (s, step, br)
                q.append(nxt)
    return []
