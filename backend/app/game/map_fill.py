"""Random filling of a base map in the Workshop map editor (D4 v3: «Случайное наполнение»).

The author asks for N members of a library group (optionally inside one of the map's zones). Every call
first drops the unpinned generated layer (ids ``gen-*``), then places again with the given seed: the same
seed gives the same map, «reroll» is a new seed, pinned objects and hand-placed ones never move.
Nothing is stored: the editor gets a new draft and saves it like any other edit.

Every refusal is explained in words an author understands (which zone, how many of its cells are walls,
taken, kept free near an entrance or on the way between exits).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from app.game import rules as rules_mod
from app.game.capacity import category_of, compute_capacity
from app.game.catalog import Catalog, WorldObjectDef
from app.game.fill import GENERATED_PREFIXES, candidates
from app.game.placement import PlaceRequest, place
from app.game.world import MapDef, Placement

MAX_COUNT = 50

REASONS = {
    "wall": "запрещены",
    "inaccessible": "недостижимы от входа",
    "occupied": "заняты",
    "entry_reserve": "оставлены свободными у входа",
    "mandatory_path": "лежат на обязательном проходе",
}


@dataclass(frozen=True)
class MapFillRequest:
    group: str
    count: int = 1
    region: str | None = None


@dataclass
class MapFillResult:
    map: MapDef
    placed: list[str] = field(default_factory=list)
    problems: list[dict] = field(default_factory=list)


def _why(counts: dict) -> str:
    parts = [f"{v} {REASONS[k]}" for k, v in counts.items() if k in REASONS and v]
    return ", ".join(parts) if parts else "свободных клеток нет"


def _problem(code: str, text: str, group: str) -> dict:
    return {"code": code, "message": text, "group": group}


def clear_unpinned(m: MapDef) -> MapDef:
    """«Очистить незакреплённое»: drop generated objects that are not pinned."""
    keep = [o for o in m.objects if o.pinned or not o.id.startswith(GENERATED_PREFIXES)]
    return m.model_copy(update={"objects": keep})


def fill_map(m: MapDef, catalog: Catalog, requests: list[MapFillRequest], *, seed: int,
             ruleset: rules_mod.Ruleset | None = None) -> MapFillResult:
    rs = ruleset or rules_mod.load()          # the ruleset new campaigns use
    cur = clear_unpinned(m)
    res = MapFillResult(cur)
    if cur.grid is None:
        res.problems.append(_problem("no_grid", "У карты нет сетки: случайное наполнение раскладывает объекты по клеткам.", ""))
        return res
    names = {r.id for r in cur.regions}
    capy = compute_capacity(cur, rs)
    used: dict[str, int] = {}
    for o in cur.objects:
        cat = category_of(catalog.defs.get(o.ref))
        if cat:
            used[cat] = used.get(cat, 0) + 1
    targets = [(p.cell.x, p.cell.y) for p in cur.points if p.cell is not None]
    taken = {o.id for o in cur.objects} | {p.id for p in cur.points} | names
    for n, rq in enumerate(requests):
        count = max(1, min(int(rq.count), MAX_COUNT))
        g = catalog.defs.get(rq.group)
        gname = g.name if g else rq.group
        if rq.region and rq.region not in names:
            res.problems.append(_problem("region_unknown", f"Зоны «{rq.region}» на карте нет.", rq.group))
            continue
        cands, notes = candidates(catalog, rq.group, cur.setting)
        if not cands:
            why = "; ".join(notes[:3]) or "в группе нет подходящих сущностей"
            res.problems.append(_problem("empty_pool", f"Группа «{gname}» не даёт ни одного объекта: {why}.", rq.group))
            continue
        rng = random.Random(f"mapfill:{cur.id}:{seed}:{n}:{rq.group}")
        for k in range(count):
            item = rng.choice(sorted(cands))
            d = catalog.defs[item]
            cat = category_of(d)
            if cat is not None and used.get(cat, 0) + 1 > capy.budgets.get(cat, 0):
                res.problems.append(_problem(
                    "capacity", f"«{gname}»: на карте уже {used.get(cat, 0)} из {capy.budgets.get(cat, 0)} допустимых "
                                f"объектов этого типа ({capy.accessible} доступных клеток); ещё {count - k} не поместились.",
                    rq.group))
                break
            blocking = isinstance(d, WorldObjectDef) and bool(d.blocks_movement.get(d.initial_state, False))
            req = PlaceRequest(ref=item, kinds=(d.kind,) + ((d.subtype,) if getattr(d, "subtype", None) else ()),
                               groups=(rq.group,), region=rq.region, blocking=blocking)
            out = place(cur, [req], existing=cur.objects, seed=seed, ruleset=rs, targets=targets,
                        salt=f"mapfill:{n}:{k}")
            if out.refusals:
                r = out.refusals[0]
                where = f"в зоне «{rq.region}»" if rq.region else "на карте"
                res.problems.append(_problem(
                    r.code, f"«{gname}»: {where} не осталось подходящей клетки — из {r.counts.get('cells', 0)} клеток "
                            f"{_why(r.counts)}; ещё {count - k} не поместились.", rq.group))
                break
            cell = out.cells[0]
            base = f"gen-{rq.group.split('.')[-1]}"[:40]
            pid, i = base, 2
            while pid in taken:
                pid, i = f"{base}-{i}", i + 1
            taken.add(pid)
            p = Placement(id=pid, ref=item, cell=None if cell is None else {"x": cell[0], "y": cell[1]})
            cur = cur.model_copy(update={"objects": [*cur.objects, p]})
            res.placed.append(pid)
            if cat:
                used[cat] = used.get(cat, 0) + 1
    res.map = cur
    return res
