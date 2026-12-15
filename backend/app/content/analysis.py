"""Structural and bounded state analysis of a compiled G1 scenario + a control playthrough (N4).

What is checked, and what is NOT (stated in every report so nobody reads more into it):

1. Graph (edges = goto targets of every choice branch): nodes unreachable from the start even if
   every condition held; no ending reachable at all.
2. Bounded abstract state search over (node, flags, items held by the party, spent once-choices).
   Conditions are evaluated exactly as the engine does (an item counts if ANY hero holds it).
   Both outcomes of every check are treated as possible (a roll of 6+6 always succeeds and 1+1
   always fails in G1, so this is exact, not an approximation). Finds:
     - `no_ending`: no ending reachable from the start state;
     - `unreachable_node`: a node never entered in any reachable state (e.g. a door whose key is
       only given behind it);
     - `soft_lock`: a reachable state from which no ending is reachable any more (players can be
       stuck through choices and/or bad luck).
   NOT modelled: hit points and defeat/recovery (defeat returns to the last rest/start node and
   never removes items or flags, so it cannot create a soft lock in G1 rules), turn order, map
   positions, text. The search stops at MAX_STATES; then the result says `complete: false`.
3. Control playthrough: the shortest abstract path to an ending is replayed on the REAL engine
   (app.adventure.engine, same functions the server calls) with forced dice; defeat is handled by
   the engine's own recovery and the path is re-planned. Success means one concrete way through
   on the current engine — not that every way works.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

from app.adventure import engine
from app.adventure.scenario import EFlag, EGive, EGoto, ETake, Scenario
from app.library.manifest import Problem

MAX_STATES = 200_000  # Black Tower: 76 962 states, complete in ~1.5 s


@dataclass(frozen=True)
class AState:
    node: str
    flags: frozenset  # (name, value)
    items: frozenset  # item ids held by the party
    used: frozenset  # "node/choice" keys of spent once-choices


def _cond(st: AState, c) -> bool:
    flags = dict(st.flags)
    if c.flag is not None:
        return flags.get(c.flag) == c.equals
    if c.no_flag is not None:
        return not flags.get(c.no_flag)
    if c.item is not None:
        return c.item in st.items
    return (c.no_item or "") not in st.items


def _apply(st: AState, effects: list) -> tuple[AState, bool]:
    flags, items, node = dict(st.flags), set(st.items), st.node
    moved = False
    for e in effects:
        if isinstance(e, EFlag):
            flags[e.name] = e.value
        elif isinstance(e, EGive):
            items.add(e.item)
        elif isinstance(e, ETake):
            items.discard(e.item)
        elif isinstance(e, EGoto):
            node, moved = e.node, True
            break
    return AState(node, frozenset(flags.items()), frozenset(items), st.used), moved


def moves(scn: Scenario, st: AState) -> list[tuple[str, str, AState]]:
    """(choice id, branch name, next state) for every available choice and outcome."""
    n = scn.node[st.node]
    if n.ending is not None:
        return []
    out = []
    for c in n.choices:
        key = f"{n.id}/{c.id}"
        if c.once and key in st.used:
            continue
        if not all(_cond(st, r) for r in c.requires):
            continue
        base = AState(st.node, st.flags, st.items, st.used | {key} if c.once else st.used)
        for name, eff in c.branches():
            nxt, _ = _apply(base, list(eff))
            out.append((c.id, name, nxt))
    return out


def _initial(scn: Scenario) -> AState:
    return AState(scn.start, frozenset(), frozenset(i for h in scn.heroes for i in h.items), frozenset())


@dataclass
class Report:
    complete: bool = True
    states: int = 0
    graph_unreachable: list[str] = field(default_factory=list)
    unreachable: list[str] = field(default_factory=list)
    endings_reachable: list[str] = field(default_factory=list)
    soft_locks: list[dict[str, Any]] = field(default_factory=list)
    path: list[tuple[str, str, str]] = field(default_factory=list)  # (node, choice, branch)

    def as_dict(self) -> dict[str, Any]:
        return {"complete": self.complete, "states": self.states, "graph_unreachable": self.graph_unreachable,
                "unreachable": self.unreachable, "endings_reachable": self.endings_reachable,
                "soft_locks": self.soft_locks[:10], "path": [list(p) for p in self.path],
                "limits": "graph + bounded state search over flags/items/once-choices; both check outcomes; "
                          "hp/defeat, turn order, positions not modelled; see app/content/analysis.py"}


def analyze(scn: Scenario, max_states: int = MAX_STATES) -> tuple[Report, list[Problem]]:
    rep = Report()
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
    start = _initial(scn)
    parent: dict[AState, tuple[AState, str, str] | None] = {start: None}
    rev: dict[AState, list[AState]] = {}
    q2 = deque([start])
    ends: list[AState] = []
    while q2:
        st = q2.popleft()
        if scn.node[st.node].ending is not None:
            ends.append(st)
            continue
        for cid, br, nxt in moves(scn, st):
            rev.setdefault(nxt, []).append(st)
            if nxt not in parent:
                if len(parent) >= max_states:
                    rep.complete = False
                    continue
                parent[nxt] = (st, cid, br)
                q2.append(nxt)
    rep.states = len(parent)
    entered = {s.node for s in parent}
    rep.unreachable = sorted({n.id for n in scn.nodes} - entered)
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
        for s in parent:
            if s not in good:
                rep.soft_locks.append({"node": s.node, "flags": dict(s.flags), "items": sorted(s.items)})
        locked_nodes = sorted({x["node"] for x in rep.soft_locks})
        for nid in locked_nodes[:10]:
            probs.append(Problem(path=f"nodes[{nid}]", code="soft_lock",
                                 message="отсюда при некоторых выборах/бросках концовка становится недостижимой"))
    for nid in rep.unreachable:
        probs.append(Problem(path=f"nodes[{nid}]", code="unreachable_node",
                             message="узел недостижим ни при каких выборах и бросках"))
    if ends:
        target = min(ends, key=lambda s: _depth(parent, s))
        path, cur = [], target
        while parent[cur] is not None:
            prev, cid, br = parent[cur]
            path.append((prev.node, cid, br))
            cur = prev
        rep.path = list(reversed(path))
    return rep, probs


def _depth(parent, s) -> int:
    d = 0
    while parent[s] is not None:
        s = parent[s][0]
        d += 1
    return d


def _abstract(st) -> AState:
    return AState(st.node_id, frozenset(st.flags.items()), frozenset(i for h in st.heroes.values() for i in h.items),
                  frozenset(st.used))


def control_playthrough(scn: Scenario, max_steps: int = 400) -> dict[str, Any]:
    """Drive the real engine to an ending along planned paths, forcing dice per planned branch."""
    st, _ = engine.start(scn, "free")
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
            plan = deque(_plan_from(scn, _abstract(st)))
            if not plan:
                return {"ok": False, "reason": f"нет пути к концовке из узла {st.node_id}", "steps": steps}
        node, cid, br = plan.popleft()
        if node != st.node_id:
            plan.clear()
            continue
        hero = next(h for h, hs in st.heroes.items() if hs.hp > 0)
        forced = [6, 6] if br == "success" else [1, 1]
        engine.choose(scn, st, cid, hero, lambda label, mod: (list(forced), "control"))
        steps.append({"node": node, "choice": cid, "branch": br, "hero": hero})
    return {"ok": False, "reason": "превышен лимит шагов", "steps": steps}


def _plan_from(scn: Scenario, start: AState, max_states: int = MAX_STATES) -> list[tuple[str, str, str]]:
    parent: dict[AState, tuple[AState, str, str] | None] = {start: None}
    q = deque([start])
    while q:
        s = q.popleft()
        if scn.node[s.node].ending is not None:
            path = []
            while parent[s] is not None:
                prev, cid, br = parent[s]
                path.append((prev.node, cid, br))
                s = prev
            return list(reversed(path))
        for cid, br, nxt in moves(scn, s):
            if nxt not in parent and len(parent) < max_states:
                parent[nxt] = (s, cid, br)
                q.append(nxt)
    return []
