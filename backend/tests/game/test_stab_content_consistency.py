"""D31: an object's actions follow its real state, in every shipped definition and placement.

Automatic sweep of every world object of the core library and of all six built-in campaigns (definitions and
placed instances): no 'open' offered in a state an opening leads to, no 'close' in a closed state, no unlocking an
open thing, no plain search of a closed container that has an 'open' (searching it would read its contents
through closed doors), every placement state is declared, and placed contents can be reached from the starting
state by the object's own actions. The engine side (search never hands out a closed container's contents, the
view hides actions that do not exist in the current state) is covered in test_stab_objects."""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import _DEF, builtin_ids, core_catalog, load_builtin
from app.game.catalog import WorldObjectDef


def _all_defs() -> dict[str, WorldObjectDef]:
    defs = {r: d for r, d in core_catalog().defs.items() if isinstance(d, WorldObjectDef)}
    for cid in builtin_ids():
        for raw in load_builtin(cid).defs:
            d = _DEF.validate_python(raw)
            if isinstance(d, WorldObjectDef):
                defs[d.id] = d
    return defs


DEFS = _all_defs()


def _offered(d: WorldObjectDef, state: str):
    return [it for it in d.interactions if not it.from_states or state in it.from_states]


def _contradictions(d: WorldObjectDef) -> list[str]:
    out = []
    opened = {it.to_state for it in d.interactions if it.action == "open" and it.to_state}
    closed = {it.to_state for it in d.interactions if it.action == "close" and it.to_state}
    for s in d.states:
        acts = _offered(d, s)
        names = {it.action for it in acts}
        if "open" in names and s in opened:
            out.append(f"open offered while already '{s}'")
        if "close" in names and s in closed:
            out.append(f"close offered while already '{s}'")
        if names & {"unlock", "pick_lock"} and s in opened:
            out.append(f"unlock offered while open '{s}'")
        # a search that changes nothing while the container is shut would read its contents through closed doors;
        # a search that reveals (a secret door: hidden -> found) is a discovery, not access
        if opened and s not in opened and any(it.action == "search" and not it.to_state for it in acts):
            out.append(f"plain search of a closed container in '{s}'")
    return out


@pytest.mark.parametrize("ref", sorted(DEFS))
def test_definition_actions_match_states(ref):
    assert _contradictions(DEFS[ref]) == []


def _reachable(d: WorldObjectDef, start: str) -> set[str]:
    seen, todo = {start}, [start]
    while todo:
        s = todo.pop()
        for it in _offered(d, s):
            if it.to_state and it.to_state not in seen:
                seen.add(it.to_state)
                todo.append(it.to_state)
    return seen


def _contents_reachable(d: WorldObjectDef, start: str) -> bool:
    states = _reachable(d, start)
    opens = [it for it in d.interactions if it.action == "open"]
    if opens:
        to = {it.to_state for it in opens if it.to_state}
        return bool(states & to) if to else any(_offered(d, s) and any(i.action == "open" for i in _offered(d, s)) for s in states)
    searches = [it for it in d.interactions if it.action == "search"]
    if searches:
        return any(any(i.action == "search" for i in _offered(d, s)) for s in states)
    return True


def _placements():
    for cid in builtin_ids():
        b = load_builtin(cid)
        for m in b.maps.values():
            for p in m.objects:
                yield cid, f"map {m.id}", p
        for sc in b.campaign.scenes:
            for p in sc.placements:
                yield cid, f"scene {sc.id}", p


PLACED = [(cid, where, p) for cid, where, p in _placements() if p.ref in DEFS]


def test_sweep_covers_every_campaign():
    assert len(DEFS) >= 150
    covered = {cid for cid, _, _ in PLACED}
    assert len(covered) >= 5
    for cid in set(builtin_ids()) - covered:   # only a campaign without any placed world object may be absent
        assert not any(p.ref in DEFS for c, _w, p in _placements() if c == cid), cid


@pytest.mark.parametrize("cid,where,p", PLACED, ids=[f"{c}:{w}:{p.id}" for c, w, p in PLACED])
def test_placements_are_consistent(cid, where, p):
    d = DEFS[p.ref]
    start = p.state or d.initial_state
    assert start in d.states, f"{p.id}: undeclared state {start}"
    if p.contents:
        assert _contents_reachable(d, start), f"{p.id} ({p.ref}) holds {p.contents} but its contents can never be reached"
