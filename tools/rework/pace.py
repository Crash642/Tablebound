"""Pace of the built-in story campaigns: how far a party walks between the things that matter.

For every scene of a campaign it takes the shortest real route entry → required interactions → forward exit on
the scene's grid (8-neighbour moves, no corner cutting between two walls, objects that block movement and the
cells of characters avoided — the movement rules of ``app.game.capacity``), and reports

* required / optional interactions (required: what the forward exit's condition needs, resolved through the
  placements of this scene that set the flag / give the item / are the quest's target, one level of their own
  conditions included; optional: every other placement with something to do);
* steps between consecutive required stops and in total;
* the longest empty stretch (route cells with nothing to do within two cells);
* backtracking (route steps that move away from the exit);
* decisions (dialogue nodes, or objects, where two or more answers / actions change different things for
  the rest of the story: flags some condition reads, quests started, fights started);
* the distance from the entry to the first meaningful interaction.

    python tools/rework/pace.py [--campaigns witches,shadow_kingdom] [--before HEAD] [--out file.md]

``--before`` reads the same files from a git revision and prints a before/after table.
Only the campaign files are read; nothing is published or written except ``--out``.
"""

from __future__ import annotations

import argparse
import itertools
import json
import subprocess
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend")]

from app.game.capacity import neighbours, shortest_path, static_free  # noqa: E402
from app.game.world import MapDef  # noqa: E402

CAMPAIGNS = ("witches", "shadow_kingdom")
Cell = tuple[int, int]


# ------------------------------------------------------------------ loading
def _read(cid: str, rel: str, rev: str | None) -> dict:
    path = f"backend/content/campaigns/{cid}/{rel}"
    if rev is None:
        return json.loads((ROOT / path).read_text(encoding="utf-8"))
    out = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=ROOT, capture_output=True, check=True).stdout
    return json.loads(out.decode("utf-8"))


def load(cid: str, rev: str | None = None) -> tuple[dict, dict[str, dict], dict[tuple[str, int], MapDef]]:
    camp = _read(cid, "campaign.json", rev)
    defs = {d["id"]: d for d in _read(cid, "defs.json", rev)["definitions"]}
    maps: dict[tuple[str, int], MapDef] = {}
    for s in camp["scenes"]:
        key = (s["map_id"], s["map_version"])
        if key not in maps:
            maps[key] = MapDef.model_validate(_read(cid, f"maps/{s['map_id']}.json", rev))
    return camp, defs, maps


# ------------------------------------------------------------------ what a placement does
def _ops_of(d: dict) -> list[tuple[dict, list[dict]]]:
    """(condition, ops) pairs a placement can produce: interactions and dialogue answers (success and failure)."""
    out = []
    for it in d.get("interactions", []):
        out.append((it.get("condition") or {}, it.get("ops") or []))
    return out


def _dialogue_ops(d: dict, defs: dict[str, dict]) -> list[tuple[dict, list[dict]]]:
    out = []
    for did in d.get("dialogues", []):
        for n in defs.get(did, {}).get("nodes", []):
            for o in n.get("options", []):
                out.append((o.get("condition") or {}, (o.get("ops") or []) + (o.get("fail_ops") or [])))
    return out


def produced(d: dict, defs: dict[str, dict]) -> list[tuple[dict, list[dict]]]:
    return _ops_of(d) + (_dialogue_ops(d, defs) if d.get("kind") == "npc" else [])


def meaningful(d: dict | None, defs: dict[str, dict]) -> bool:
    if d is None:
        return False
    if d.get("kind") in ("npc",):
        return bool(d.get("dialogues"))
    if d.get("kind") == "enemy":
        return True
    return any(it.get("ops") or it.get("text") or d.get("fill_group") for it in d.get("interactions", []))


def gives(ops: list[dict], need: tuple[str, str]) -> bool:
    kind, val = need
    for op in ops:
        if kind == "flag" and op.get("op") == "set_flag" and op.get("flag") == val and op.get("value", True):
            return True
        if kind == "item" and op.get("op") == "give_item" and op.get("item") == val:
            return True
    return False


def needs_of(cond: dict, defs: dict[str, dict]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if cond.get("flag"):
        out.append(("flag", cond["flag"]))
    if cond.get("has_item"):
        out.append(("item", cond["has_item"]))
    q = cond.get("quest_done")
    if q and q in defs:
        ob = defs[q].get("objective", {})
        if ob.get("type") == "flag" and ob.get("flag"):
            out.append(("flag", ob["flag"]))
        elif ob.get("type") in ("defeat", "interact") and ob.get("target"):
            out.append(("target", ob["target"]))
    return out


# ------------------------------------------------------------------ grid
def _blocked(scene: dict, defs: dict[str, dict]) -> set[Cell]:
    out: set[Cell] = set()
    for p in scene.get("placements", []):
        d = defs.get(p["ref"])
        c = p.get("cell")
        if d is None or c is None:
            continue
        cell = (c["x"], c["y"])
        if d.get("kind") in ("npc", "enemy"):
            out.add(cell)
        elif d.get("kind") == "world_object":
            st = p.get("state") or d.get("initial_state", "default")
            if (d.get("blocks_movement") or {}).get(st):
                out.add(cell)
    return out


def _dist_field(m: MapDef, goal: Cell, blocked: set[Cell]) -> dict[Cell, int]:
    dist = {goal: 0}
    q = deque([goal])
    while q:
        cur = q.popleft()
        for n in neighbours(cur, "chebyshev"):
            if n in dist or not static_free(m, n) or n in blocked:
                continue
            if n[0] != cur[0] and n[1] != cur[1] and not static_free(m, (n[0], cur[1])) \
                    and not static_free(m, (cur[0], n[1])):
                continue
            dist[n] = dist[cur] + 1
            q.append(n)
    return dist


def _stand_cells(m: MapDef, target: Cell, blocked: set[Cell]) -> list[Cell]:
    """Where a hero stands to use a placement: its own cell if free, else any free neighbour."""
    cells = [] if target in blocked else [target]
    cells += [n for n in neighbours(target, "chebyshev") if static_free(m, n) and n not in blocked]
    return cells


def _walk(m: MapDef, a: Cell, b: Cell, blocked: set[Cell]) -> list[Cell] | None:
    stands = _stand_cells(m, b, blocked) if b in blocked else [b]
    best = None
    for s in stands:
        p = shortest_path(m, a, s, blocked=frozenset(blocked))
        if p is not None and (best is None or len(p) < len(best)):
            best = p
    return best


# ------------------------------------------------------------------ per scene
def forward_order(camp: dict) -> list[tuple[str, dict | None]]:
    """Scenes in the order a party meets them (BFS from the start), each with its forward transition: the way on
    that is not the way back to where the party came from, preferring a scene that itself leads further (a side
    room with a single door is not "forward")."""
    seen = [camp["start_scene"]]
    parent: dict[str, str | None] = {camp["start_scene"]: None}
    i = 0
    while i < len(seen):
        sid = seen[i]
        for t in camp["transitions"]:
            if t["from_scene"] == sid and t["to_scene"] not in seen:
                seen.append(t["to_scene"])
                parent[t["to_scene"]] = sid
        i += 1

    def leads_on(to: str, frm: str) -> bool:
        return any(t["from_scene"] == to and t["to_scene"] != frm for t in camp["transitions"])
    out = []
    for sid in seen:
        cands = [t for t in camp["transitions"] if t["from_scene"] == sid and t["to_scene"] != parent.get(sid)]
        cands.sort(key=lambda t: (not leads_on(t["to_scene"], sid), seen.index(t["to_scene"])))
        out.append((sid, cands[0] if cands else None))
    return out


def _flags_read(camp: dict, defs: dict[str, dict]) -> set[str]:
    read: set[str] = set()

    def walk(x):
        if isinstance(x, dict):
            for k in ("condition", "c"):
                c = x.get(k)
                if isinstance(c, dict):
                    for f in (c.get("flag"), c.get("flag_absent")):
                        if f:
                            read.add(f)
            if x.get("type") == "flag" and x.get("flag"):
                read.add(x["flag"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(camp)
    walk(list(defs.values()))
    return read


def _signature(ops: list[dict], read: set[str]) -> frozenset:
    """What an answer or an action changes for the rest of the story: flags some condition reads, quests it
    starts, fights it starts."""
    out = set()
    for op in ops:
        if op.get("op") == "set_flag" and op.get("flag") in read:
            out.add(("flag", op["flag"]))
        elif op.get("op") == "start_quest":
            out.add(("quest", op["quest"]))
        elif op.get("op") == "spawn_encounter":
            out.add(("fight", op["encounter"]))
    return frozenset(out)


def scene_pace(camp: dict, defs: dict[str, dict], maps: dict, sid: str, fwd: dict | None) -> dict:
    scene = next(s for s in camp["scenes"] if s["id"] == sid)
    m = maps[(scene["map_id"], scene["map_version"])]
    pts = {p.id: (p.cell.x, p.cell.y) for p in m.points if p.cell is not None}
    entry = pts.get(camp["start_point"] if sid == camp["start_scene"] else "entry") or pts.get("entry")
    exit_cell = pts.get(fwd["from_point"]) if fwd else None
    blocked = _blocked(scene, defs)
    pls = [(p["id"], defs.get(p["ref"]), (p["cell"]["x"], p["cell"]["y"])) for p in scene.get("placements", [])
           if p.get("cell")]
    useful = [(pid, d, c) for pid, d, c in pls if meaningful(d, defs)]

    # required: resolve the forward exit's condition through this scene's placements
    required: list[tuple[str, Cell]] = []
    todo = needs_of((fwd or {}).get("condition") or {}, defs)
    done_needs: set[tuple[str, str]] = set()
    while todo:
        need = todo.pop(0)
        if need in done_needs:
            continue
        done_needs.add(need)
        cands = []
        for pid, d, c in pls:
            if d is None:
                continue
            if need[0] == "target":
                if d["id"] == need[1]:
                    cands.append((pid, c, {}))
                continue
            for cond, ops in produced(d, defs):
                if gives(ops, need):
                    cands.append((pid, c, cond))
        if not cands:
            continue
        # the cheapest producer: no further condition first, then nearest to the entry
        dist = _dist_field(m, entry, blocked) if entry else {}

        def cost(x):
            stands = _stand_cells(m, x[1], blocked)
            return (len(needs_of(x[2], defs)), min((dist.get(s, 999) for s in stands), default=999))
        pid, c, cond = min(cands, key=cost)
        if pid not in [r[0] for r in required]:
            required.append((pid, c))
        todo += [n for n in needs_of(cond, defs) if n not in done_needs]

    # route: the best order of the required stops (they are few), entry → stops → exit
    def route_for(order) -> tuple[int, list[int], list[Cell]] | None:
        cur, total, segs, path = entry, 0, [], [entry]
        for _, c in order:
            p = _walk(m, cur, c, blocked)
            if p is None:
                return None
            segs.append(len(p) - 1)
            total += len(p) - 1
            path += p[1:]
            cur = p[-1]
        if exit_cell is not None:
            p = _walk(m, cur, exit_cell, blocked)
            if p is None:
                return None
            segs.append(len(p) - 1)
            total += len(p) - 1
            path += p[1:]
        return total, segs, path

    best = None
    if entry is not None and m.grid is not None:
        orders = itertools.permutations(required) if len(required) <= 6 else [required]
        for order in orders:
            r = route_for(order)
            if r is not None and (best is None or r[0] < best[0]):
                best = r
    total, segs, path = best if best else (0, [], [])

    near = {c for _, _, c in useful}
    empty_run = longest = 0
    for cell in path:
        if any(max(abs(cell[0] - c[0]), abs(cell[1] - c[1])) <= 2 for c in near):
            empty_run = 0
        else:
            empty_run += 1
            longest = max(longest, empty_run)
    back = 0
    if exit_cell is not None and path:
        dfield = _dist_field(m, exit_cell, blocked - {exit_cell})
        for a, b in zip(path, path[1:]):
            if dfield.get(b, 0) > dfield.get(a, 0):
                back += 1
    first = None
    if entry is not None and useful:
        dist = _dist_field(m, entry, blocked)
        first = min((min((dist.get(s, 999) for s in _stand_cells(m, c, blocked)), default=999)
                     for _, _, c in useful), default=None)

    read = _flags_read(camp, defs)
    decisions = 0
    for _, d, _ in pls:
        if not d or d.get("kind") != "npc":
            continue
        for did in d.get("dialogues", []):
            for n in defs.get(did, {}).get("nodes", []):
                sets = []
                for o in n.get("options", []):
                    fl = _signature(o.get("ops", []), read)
                    if fl:
                        sets.append(fl)
                if len(set(sets)) >= 2:
                    decisions += 1
    # an object whose interactions lead to different states with different flags is a decision too
    for _, d, _ in pls:
        if d and d.get("kind") == "world_object":
            outs = {_signature(it.get("ops", []), read) for it in d.get("interactions", [])}
            outs.discard(frozenset())
            if len(outs) >= 2:
                decisions += 1
    return {"scene": sid, "required": [r[0] for r in required],
            "optional": [pid for pid, _, _ in useful if pid not in [r[0] for r in required]],
            "steps": total, "segments": segs, "longest_empty": longest, "backtrack": back,
            "decisions": decisions, "first_meaningful": first}


def campaign_pace(cid: str, rev: str | None = None) -> list[dict]:
    camp, defs, maps = load(cid, rev)
    return [scene_pace(camp, defs, maps, sid, fwd) for sid, fwd in forward_order(camp)]


# ------------------------------------------------------------------ report
def _row(r: dict | None) -> list[str]:
    if r is None:
        return ["—"] * 7
    return [f"{len(r['required'])}/{len(r['optional'])}", str(r["steps"]),
            "·".join(map(str, r["segments"])) or "—", str(r["longest_empty"]), str(r["backtrack"]),
            str(r["decisions"]), "—" if r["first_meaningful"] is None else str(r["first_meaningful"])]


def report(cids: list[str], before: str | None) -> str:
    lines = ["# Pace of the built-in campaigns", "",
             "Columns: req/opt — required and optional interactions; steps — shortest route entry → required → "
             "forward exit; segments — steps between stops; empty — longest stretch with nothing to do within two "
             "cells; back — steps away from the exit; dec — decision points; first — steps to the first "
             "meaningful interaction.", ""]
    for cid in cids:
        now = {r["scene"]: r for r in campaign_pace(cid)}
        old = {r["scene"]: r for r in campaign_pace(cid, before)} if before else {}
        lines += [f"## {cid}", ""]
        head = ["scene", "req/opt", "steps", "segments", "empty", "back", "dec", "first"]
        if before:
            lines.append("| scene | " + " | ".join(f"{h} (before → after)" for h in head[1:]) + " |")
            lines.append("|" + "---|" * len(head))
            for sid in list(dict.fromkeys(list(old) + list(now))):
                a, b = _row(old.get(sid)), _row(now.get(sid))
                lines.append(f"| {sid} | " + " | ".join(f"{x} → {y}" for x, y in zip(a, b)) + " |")
        else:
            lines.append("| " + " | ".join(head) + " |")
            lines.append("|" + "---|" * len(head))
            for sid, r in now.items():
                lines.append(f"| {sid} | " + " | ".join(_row(r)) + " |")
        tot = lambda rs, k: sum(r[k] for r in rs.values())  # noqa: E731
        if before:
            lines += ["", f"Totals: steps {tot(old, 'steps')} → {tot(now, 'steps')}; backtracking "
                          f"{tot(old, 'backtrack')} → {tot(now, 'backtrack')}; decisions {tot(old, 'decisions')} → "
                          f"{tot(now, 'decisions')}; required interactions "
                          f"{sum(len(r['required']) for r in old.values())} → "
                          f"{sum(len(r['required']) for r in now.values())}."]
        lines += ["", "Required stops per scene (after): " + "; ".join(
            f"{s}: {', '.join(r['required']) or '—'}" for s, r in now.items()), ""]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--campaigns", default=",".join(CAMPAIGNS))
    ap.add_argument("--before", default="", help="git revision to compare with (e.g. HEAD)")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    text = report([c for c in a.campaigns.split(",") if c], a.before or None)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
