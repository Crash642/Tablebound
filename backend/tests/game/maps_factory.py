"""Fixture helpers for the MAPS/preparation tests (test_maps_*.py). Original test content only."""

from __future__ import annotations

from app.game.testmaps import demo_catalog
from app.game.world import Campaign, Cell, Grid, MapDef, Placement, Point, Rect, Region, Scene, Transition

POINT_LETTERS = {"E": "entry", "X": "exit", "S": "spawn"}


def ascii_map(mid: str, rows: list[str], *, regions: list[Region] | None = None, extra_points: dict | None = None,
              objects: list[Placement] | None = None, version: int = 1) -> tuple[MapDef, dict[str, tuple[int, int]]]:
    """'#' wall, '.' free, E/X/S entry/exit/spawn points (ids entry/exit/spawn, numbered when repeated),
    lowercase letters = free cells returned as marks for placing objects."""
    marks: dict[str, tuple[int, int]] = {}
    points: list[Point] = []
    counts: dict[str, int] = {}
    blocked = []
    for y, row in enumerate(rows):
        out = []
        for x, ch in enumerate(row):
            if ch in POINT_LETTERS:
                kind = POINT_LETTERS[ch]
                counts[kind] = counts.get(kind, 0) + 1
                pid = kind if counts[kind] == 1 else f"{kind}{counts[kind]}"
                points.append(Point(id=pid, kind=kind, cell=Cell(x=x, y=y)))
                out.append(".")
            elif ch.islower():
                marks[ch] = (x, y)
                out.append(".")
            else:
                out.append(ch)
        blocked.append("".join(out))
    for pid, (kind, (x, y)) in (extra_points or {}).items():
        points.append(Point(id=pid, kind=kind, cell=Cell(x=x, y=y)))
    m = MapDef(id=mid, version=version, name=f"Map {mid}", grid=Grid(cols=len(rows[0]), rows=len(rows), cell_px=50),
               blocked=blocked, points=points, regions=regions or [], objects=objects or [])
    return m, marks


def pl(pid: str, ref: str, cell: tuple[int, int] | None, **kw) -> Placement:
    return Placement(id=pid, ref=ref, cell=None if cell is None else Cell(x=cell[0], y=cell[1]), **kw)


def scene(sid: str, m: MapDef, placements: list[Placement] = (), **kw) -> Scene:
    return Scene(id=sid, map_id=m.id, map_version=m.version, name=f"Scene {sid}", placements=list(placements), **kw)


def tr(tid: str, a: str, ap: str, b: str, bp: str, two_way: bool = True, **kw) -> Transition:
    return Transition(id=tid, from_scene=a, from_point=ap, to_scene=b, to_point=bp, two_way=two_way, **kw)


def campaign(scenes: list[Scene], transitions: list[Transition] = (), *, start: tuple[str, str] | None = None,
             kind: str = "story", seed: int = 7, **kw) -> Campaign:
    start = start or (scenes[0].id, "entry")
    return Campaign(id="c.test", name="Test campaign", kind=kind, scenes=scenes, transitions=list(transitions),
                    start_scene=start[0], start_point=start[1], seed=seed, ruleset="builtin-fallback", **kw)


def maps_of(*ms: MapDef) -> dict[str, MapDef]:
    return {f"{m.id}@{m.version}": m for m in ms}


def terminal_room(mid: str = "m.vault") -> MapDef:
    m, _ = ascii_map(mid, ["#####", "#E..#", "#####"])
    return m


# Two rooms joined by a doorway at 'd'; 'k' west room, 'q' east room, X exit in the east room.
TWO_ROOMS = [
    "#########",
    "#E.k#q..#",
    "#...d..X#",
    "#...#...#",
    "#########",
]


def two_rooms(mid: str = "m.rooms") -> tuple[MapDef, dict]:
    return ascii_map(mid, TWO_ROOMS)


def cat():
    return demo_catalog()


def codes(issues, level: str | None = None) -> set[str]:
    return {i.code for i in issues if level is None or i.level == level}


def region(rid: str, x: int, y: int, w: int, h: int, purpose: str = "placement", kinds=(), groups=()) -> Region:
    return Region(id=rid, purpose=purpose, rects=[Rect(x=x, y=y, w=w, h=h)], kinds=list(kinds), groups=list(groups))
