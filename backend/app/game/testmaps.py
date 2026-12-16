"""Original procedural test maps + a tiny demo catalog (pure code, deterministic from a seed).

Used by the preparation tests and by the S6/S7 experiments. Nothing here is third-party
material: every map is generated from the seed by the functions below.

Shapes (master task §7.2 capacity bullet):
- ``open_field``  — big free area with a few scattered rocks;
- ``corridors``   — 1-cell maze corridors (recursive backtracker on an odd grid);
- ``water``       — lakes and wall segments, one carved bridge path from entry to exit;
- ``small_room``  — a few cells inside walls;
- ``large_hall``  — big hall with a pillar lattice;
- ``rooms_chain`` — N rooms joined by 1-cell doorways (returns the doorway cells, used for doors).

Every map has an ``entry`` point at the west side and an ``exit`` point at the east side.
"""

from __future__ import annotations

import random

from app.game.catalog import (
    Behaviour,
    Catalog,
    CharacterBody,
    ClassDef,
    ConsumableDef,
    EnemyDef,
    EventDef,
    GroupDef,
    HeroTemplateDef,
    Interaction,
    ItemDef,
    Objective,
    QuestDef,
    WorldObjectDef,
)
from app.game.world import Cell, Grid, MapDef, Point, Rect, Region

Cells = list[tuple[int, int]]


def _rng(kind: str, seed: int) -> random.Random:
    return random.Random(f"testmap:{kind}:{seed}")


def _map(mid: str, name: str, rows: list[list[str]], entry: tuple[int, int], exit_: tuple[int, int],
         regions: list[Region] | None = None, tags: list[str] | None = None) -> MapDef:
    for (x, y) in (entry, exit_):
        rows[y][x] = "."
    blocked = ["".join(r) for r in rows]
    return MapDef(id=mid, name=name, grid=Grid(cols=len(rows[0]), rows=len(rows), cell_px=64),
                  blocked=blocked,
                  points=[Point(id="entry", kind="entry", cell=Cell(x=entry[0], y=entry[1])),
                          Point(id="exit", kind="exit", cell=Cell(x=exit_[0], y=exit_[1]))],
                  regions=regions or [], tags=tags or ["testmap"])


def _walled(cols: int, rows: int, fill: str = ".") -> list[list[str]]:
    g = [[fill] * cols for _ in range(rows)]
    for x in range(cols):
        g[0][x] = g[rows - 1][x] = "#"
    for y in range(rows):
        g[y][0] = g[y][cols - 1] = "#"
    return g


def _carve_path(g: list[list[str]], a: tuple[int, int], b: tuple[int, int], rng: random.Random) -> None:
    """Carve a monotone-ish wandering 1-cell path from a to b (inclusive)."""
    x, y = a
    g[y][x] = "."
    while (x, y) != b:
        if x != b[0] and (y == b[1] or rng.random() < 0.6):
            x += 1 if b[0] > x else -1
        else:
            y += 1 if b[1] > y else -1
        g[y][x] = "."


def open_field(seed: int = 0, cols: int = 24, rows: int = 16, rocks: float = 0.04) -> MapDef:
    rng = _rng("open", seed)
    g = _walled(cols, rows)
    for y in range(1, rows - 1):
        for x in range(2, cols - 2):
            if rng.random() < rocks:
                g[y][x] = "#"
    mid = rows // 2
    return _map(f"tm.open.{seed}", f"Open field {seed}", g, (1, mid), (cols - 2, mid),
                regions=[Region(id="east_half", purpose="placement", rects=[Rect(x=cols // 2, y=1, w=cols // 2 - 1, h=rows - 2)],
                                kinds=["container"])], tags=["testmap", "open"])


def corridors(seed: int = 0, cols: int = 31, rows: int = 21) -> MapDef:
    cols |= 1
    rows |= 1
    rng = _rng("corr", seed)
    g = [["#"] * cols for _ in range(rows)]
    start = (1, 1)
    stack = [start]
    g[1][1] = "."
    while stack:
        x, y = stack[-1]
        opts = [(dx, dy) for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2))
                if 0 < x + dx < cols - 1 and 0 < y + dy < rows - 1 and g[y + dy][x + dx] == "#"]
        if not opts:
            stack.pop()
            continue
        dx, dy = rng.choice(opts)
        g[y + dy // 2][x + dx // 2] = "."
        g[y + dy][x + dx] = "."
        stack.append((x + dx, y + dy))
    return _map(f"tm.corr.{seed}", f"Corridors {seed}", g, (1, 1), (cols - 2, rows - 2), tags=["testmap", "corridors"])


def water(seed: int = 0, cols: int = 30, rows: int = 20, lakes: int = 5, walls: int = 6) -> MapDef:
    rng = _rng("water", seed)
    g = _walled(cols, rows)
    for _ in range(lakes):
        cx, cy = rng.randrange(3, cols - 3), rng.randrange(2, rows - 2)
        r = rng.randrange(2, 5)
        for y in range(max(1, cy - r), min(rows - 1, cy + r + 1)):
            for x in range(max(1, cx - r), min(cols - 1, cx + r + 1)):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                    g[y][x] = "#"
    for _ in range(walls):
        x, y = rng.randrange(2, cols - 2), rng.randrange(2, rows - 2)
        horiz = rng.random() < 0.5
        for i in range(rng.randrange(3, 8)):
            xx, yy = (x + i, y) if horiz else (x, y + i)
            if 0 < xx < cols - 1 and 0 < yy < rows - 1:
                g[yy][xx] = "#"
    mid = rows // 2
    _carve_path(g, (1, mid), (cols - 2, mid), rng)
    return _map(f"tm.water.{seed}", f"Lakes {seed}", g, (1, mid), (cols - 2, mid), tags=["testmap", "water"])


def small_room(seed: int = 0, cols: int = 6, rows: int = 5) -> MapDef:
    g = _walled(cols, rows)
    mid = rows // 2
    return _map(f"tm.small.{seed}", f"Small room {seed}", g, (1, mid), (cols - 2, mid), tags=["testmap", "small"])


def large_hall(seed: int = 0, cols: int = 60, rows: int = 40, pillar_every: int = 6) -> MapDef:
    rng = _rng("hall", seed)
    g = _walled(cols, rows)
    off = rng.randrange(0, pillar_every)
    for y in range(3, rows - 3, pillar_every):
        for x in range(3 + off, cols - 3, pillar_every):
            g[y][x] = g[y][x + 1] = g[y + 1][x] = g[y + 1][x + 1] = "#"
    mid = rows // 2
    return _map(f"tm.hall.{seed}", f"Large hall {seed}", g, (1, mid), (cols - 2, mid), tags=["testmap", "hall"])


def rooms_chain(seed: int = 0, rooms: int = 3, room_w: int = 6, room_h: int = 5) -> tuple[MapDef, Cells]:
    """Rooms left-to-right joined by doorways (1 cell in the shared wall). Returns (map, doorways west->east)."""
    rng = _rng("rooms", seed)
    cols = rooms * (room_w + 1) + 1
    rows = room_h + 2
    g = [["#"] * cols for _ in range(rows)]
    doorways: Cells = []
    for r in range(rooms):
        x0 = 1 + r * (room_w + 1)
        for y in range(1, rows - 1):
            for x in range(x0, x0 + room_w):
                g[y][x] = "."
        if r < rooms - 1:
            dx, dy = x0 + room_w, rng.randrange(1, rows - 1)
            g[dy][dx] = "."
            doorways.append((dx, dy))
    regions = [Region(id=f"room{r}", purpose="area", rects=[Rect(x=1 + r * (room_w + 1), y=1, w=room_w, h=room_h)])
               for r in range(rooms)]
    m = _map(f"tm.rooms.{seed}.{rooms}", f"Rooms {rooms} / {seed}", g, (1, rows // 2), (cols - 2, rows // 2),
             regions=regions, tags=["testmap", "rooms"])
    return m, doorways


SHAPES = {"open_field": open_field, "corridors": corridors, "water": water, "small_room": small_room,
          "large_hall": large_hall}


# ---------------------------------------------------------------------------- demo catalog

COLORS = ("red", "blue", "green", "gold")


def _door(color: str, consume: bool = False) -> WorldObjectDef:
    sfx = ".consume" if consume else ""
    return WorldObjectDef(
        id=f"door.{color}{sfx}", name=f"{color.title()} door{' (key breaks)' if consume else ''}", kind="world_object",
        subtype="door", states=["closed", "open"], initial_state="closed", blocks_movement={"closed": True},
        interactions=[Interaction(action="open", open_group=f"open.{color}", to_state="open", consumes_key=consume)])


def demo_catalog() -> Catalog:
    """Small original catalog: coloured keys/doors, a chest with a fill group, items, events, a quest."""
    defs: list = []
    for c in COLORS:
        defs.append(WorldObjectDef(id=f"key.{c}", name=f"{c.title()} key", kind="world_object", subtype="key", portable=True))
        defs.append(GroupDef(id=f"open.{c}", name=f"Opens {c}", kind="group", purpose="open", members=[f"key.{c}"]))
        defs.append(_door(c))
        defs.append(_door(c, consume=True))
    defs += [
        WorldObjectDef(id="door.plain", name="Plain door", kind="world_object", subtype="door", states=["closed", "open"],
                       initial_state="closed", blocks_movement={"closed": True},
                       interactions=[Interaction(action="open", to_state="open")]),
        WorldObjectDef(id="lever.gate", name="Gate lever", kind="world_object", subtype="mechanism",
                       interactions=[Interaction(action="pull", ops=[{"op": "set_flag", "flag": "gate_open"}])]),
        WorldObjectDef(id="chest.supplies", name="Supply chest", kind="world_object", subtype="container",
                       states=["closed", "open"], initial_state="closed",
                       interactions=[Interaction(action="open", to_state="open")],
                       fill_group="fill.supplies", fill_count=2),
        WorldObjectDef(id="chest.empty_pool", name="Odd chest", kind="world_object", subtype="container",
                       states=["closed", "open"], initial_state="closed",
                       interactions=[Interaction(action="open", to_state="open")],
                       fill_group="fill.scifi_only", fill_count=1),
        WorldObjectDef(id="altar.stone", name="Stone altar", kind="world_object", subtype="story_object",
                       interactions=[Interaction(action="use")]),
        WorldObjectDef(id="rubble.heap", name="Heap of rubble", kind="world_object", subtype="obstacle",
                       states=["default"], blocks_movement={"default": True}),
        ItemDef(id="gem.ruby", name="Ruby", kind="item"),
        ItemDef(id="coin.pouch", name="Coin pouch", kind="item"),
        ItemDef(id="gadget.laser", name="Laser gadget", kind="item", setting="scifi"),
        ConsumableDef(id="potion.small", name="Small potion", kind="consumable", ops=[{"op": "heal", "amount": 3}]),
        GroupDef(id="fill.supplies", name="Supplies", kind="group", purpose="fill",
                 members=["potion.small", "gem.ruby", "coin.pouch", "gadget.laser"]),
        GroupDef(id="fill.scifi_only", name="Scifi only", kind="group", purpose="fill", members=["gadget.laser"]),
        GroupDef(id="reward.loose", name="Loose rewards", kind="group", purpose="reward",
                 members=["potion.small", "coin.pouch"]),
        EnemyDef(id="goblin.scout", name="Goblin scout", kind="enemy", subtype="goblin", role="skirmisher",
                 body=CharacterBody(stats={"strength": 1, "dexterity": 2, "intellect": 0, "endurance": 1,
                                           "perception": 1, "luck": 0}),
                 behaviour=Behaviour(profile="aggressive", weights={"attack": 1.0, "advance": 1.0})),
        GroupDef(id="enc.goblins", name="Goblins", kind="group", purpose="encounter", members=["goblin.scout"]),
        EventDef(id="event.rain", name="Sudden rain", kind="event", category="neutral", impact=0.5,
                 ops=[{"op": "narrate", "text_id": "rain"}]),
        EventDef(id="event.blessing", name="Small blessing", kind="event", category="positive", impact=1.0,
                 ops=[{"op": "heal", "amount": 1, "target": "party"}]),
        EventDef(id="event.ambush", name="Ambush", kind="event", category="negative", impact=2.0,
                 ops=[{"op": "damage", "amount": 1, "target": "party"}]),
        EventDef(id="event.laser_storm", name="Laser storm", kind="event", category="negative", impact=2.0,
                 setting="scifi", ops=[{"op": "damage", "amount": 2, "target": "party"}]),
        GroupDef(id="events.wild", name="Wild events", kind="group", purpose="event_pool",
                 members=["event.rain", "event.blessing", "event.ambush", "event.laser_storm"]),
        GroupDef(id="events.scifi", name="Scifi events", kind="group", purpose="event_pool", members=["event.laser_storm"]),
        QuestDef(id="quest.ruby", name="Find the ruby", kind="quest", activation="trigger", optional=False,
                 objective=Objective(type="collect", target="gem.ruby")),
        ClassDef(id="class.warden", name="Warden", kind="class", stat_mods={"endurance": 1},
                 starting_items=["potion.small"]),
        ClassDef(id="class.scout", name="Scout", kind="class", stat_mods={"dexterity": 1}),
        ClassDef(id="class.netrunner", name="Netrunner", kind="class", setting="scifi", starting_items=["gadget.laser"]),
        ClassDef(id="class.draft", name="Draft class", kind="class", status="research_candidate"),
        HeroTemplateDef(id="hero.old_warden", name="Old warden", kind="hero_template", class_id="class.warden",
                        base_stats={"strength": 2, "dexterity": 1, "intellect": 1, "endurance": 3, "perception": 2,
                                    "luck": 1}),
        HeroTemplateDef(id="hero.runner", name="Runner", kind="hero_template", class_id="class.netrunner", setting="scifi",
                        base_stats={"strength": 1, "dexterity": 3, "intellect": 3, "endurance": 1, "perception": 1,
                                    "luck": 1}),
        QuestDef(id="quest.altar", name="Touch the altar", kind="quest", activation="trigger", optional=False,
                 objective=Objective(type="interact", target="altar.stone")),
    ]
    return Catalog(defs={d.id: d for d in defs})
