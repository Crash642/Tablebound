"""Random filling of a base map in the Workshop map editor (D4 v3: «Случайное наполнение»).

The author asks for N members of one or several library groups (optionally inside one of the map's zones); all
requests of one call are laid out together. Before an attempt the unpinned generated layer (ids ``gen-*``) is
dropped — unless ``keep_generated`` («добавить ещё»: the earlier generated objects stay and new ones are added
with fresh ids). The same seed gives the same map, «reroll» is a new seed, pinned objects and hand-placed ones
never move. Nothing is stored: the editor gets a new draft and saves it like any other edit.

Atomic (audit D4-S05): when not every requested object fits, the call is REFUSED — the input map comes back
unchanged (the draft keeps its earlier generated objects), the problems say why, ``placeable`` says how many would
fit and ``reroll_seed`` names a nearby seed that places everything (or None when no seed can help, e.g. the group
is empty or there are fewer free cells than objects). Placing only what fits is a separate explicit action
(``allow_partial``).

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
from app.game.placement import PlaceRequest, desired_regions, place, region_cells
from app.game.world import MapDef, Placement

MAX_COUNT = 50
REROLL_TRIES = 30                 # seeds seed+1 .. seed+30 are tried for a full layout
MAX_SEED = 2**31 - 1
# refusals no other seed can cure
SEED_INDEPENDENT = ("no_grid", "region_unknown", "empty_pool")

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
    ok: bool = True
    requested: int = 0
    placeable: int = 0
    reroll_seed: int | None = None


def _why(counts: dict) -> str:
    parts = [f"{v} {REASONS[k]}" for k, v in counts.items() if k in REASONS and v]
    return ", ".join(parts) if parts else "свободных клеток нет"


def _problem(code: str, text: str, group: str) -> dict:
    return {"code": code, "message": text, "group": group}


def _count(rq: MapFillRequest) -> int:
    return max(1, min(int(rq.count), MAX_COUNT))


def clear_unpinned(m: MapDef) -> MapDef:
    """«Очистить незакреплённое»: drop generated objects that are not pinned."""
    keep = [o for o in m.objects if o.pinned or not o.id.startswith(GENERATED_PREFIXES)]
    return m.model_copy(update={"objects": keep})


def _attempt(m: MapDef, catalog: Catalog, requests: list[MapFillRequest], seed: int, rs: rules_mod.Ruleset,
             keep_generated: bool, stop_on_fail: bool = False) -> MapFillResult:
    """One layout with one seed; places what fits (a partial result when something does not)."""
    cur = m if keep_generated else clear_unpinned(m)
    res = MapFillResult(cur, requested=sum(_count(r) for r in requests))
    if cur.grid is None:
        if requests:
            res.problems.append(_problem("no_grid", "У карты нет сетки: случайное наполнение раскладывает объекты "
                                                    "по клеткам.", ""))
            res.ok = False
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
        if stop_on_fail and res.problems:
            break
        count = _count(rq)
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
    res.placeable = len(res.placed)
    res.ok = not res.problems and res.placeable == res.requested
    return res


def _seed_independent(m: MapDef, catalog: Catalog, requests: list[MapFillRequest], res: MapFillResult,
                      rs: rules_mod.Ruleset, keep_generated: bool) -> bool:
    """True when no other seed can place everything: an unknown zone / empty group / no grid, or a shortfall of
    cells or budget that does not depend on WHICH members are drawn or WHERE they land. Conservative: False
    whenever the outcome may depend on the seed (blocking members, mixed budget types, overlapping zones)."""
    if any(p["code"] in SEED_INDEPENDENT for p in res.problems):
        return True
    cur = m if keep_generated else clear_unpinned(m)
    if cur.grid is None:
        return True
    pools: list[frozenset] = []
    for rq in requests:
        cands, _ = candidates(catalog, rq.group, cur.setting)
        cats, keys = set(), set()
        for item in cands:
            d = catalog.defs[item]
            if isinstance(d, WorldObjectDef) and any(d.blocks_movement.values()):
                return False                   # where a blocker lands changes what stays reachable
            cats.add(category_of(d))
            req = PlaceRequest(ref=item, kinds=(d.kind,) + ((d.subtype,) if getattr(d, "subtype", None) else ()),
                               groups=(rq.group,), region=rq.region)
            keys.add(tuple(desired_regions(cur, req)[0]))
        if len(cats) > 1 or len(keys) > 1:
            return False
        regions = next(iter(keys))
        pools.append(frozenset(region_cells(cur, regions)) if regions else frozenset({"*"}))
    # the same pool or disjoint pools: how many fit is fixed by the free cells, not by the random order
    for i, a in enumerate(pools):
        for b in pools[i + 1:]:
            if a != b and a & b:
                return False
    if any("*" in p for p in pools) and any("*" not in p for p in pools):
        return False                           # a whole-map request overlaps every zone
    return True


def fill_map(m: MapDef, catalog: Catalog, requests: list[MapFillRequest], *, seed: int,
             ruleset: rules_mod.Ruleset | None = None, allow_partial: bool = False,
             keep_generated: bool = False) -> MapFillResult:
    """Atomic random fill (see the module doc). ``m`` is never modified."""
    rs = ruleset or rules_mod.load()          # the ruleset new campaigns use
    res = _attempt(m, catalog, requests, seed, rs, keep_generated)
    if res.ok:
        return res
    if allow_partial:
        return res                             # the explicit «place what fits»: partial map, problems listed
    fixed = _seed_independent(m, catalog, requests, res, rs, keep_generated)
    reroll = None
    if not fixed:
        for s in range(seed + 1, min(seed + REROLL_TRIES, MAX_SEED) + 1):
            if _attempt(m, catalog, requests, s, rs, keep_generated, stop_on_fail=True).ok:
                reroll = s
                break
    n, total = res.placeable, res.requested
    if reroll is not None:
        hint = (f"Ничего не изменено: с зерном {seed} поместились бы только {n} из {total}. Зерно {reroll} "
                "раскладывает всё — перебросьте, или разместите только то, что помещается.")
    elif fixed:
        hint = (f"Ничего не изменено: поместятся только {n} из {total} при любом зерне — уменьшите количество, "
                "выберите другую зону или группу, освободите место, или разместите только то, что помещается.")
    else:
        hint = (f"Ничего не изменено: поместились бы только {n} из {total}, и ни одно из следующих {REROLL_TRIES} зёрен "
                "не раскладывает всё — уменьшите количество или освободите место, или разместите только то, что "
                "помещается.")
    problems = [*res.problems, _problem("not_applied", hint, "")]
    return MapFillResult(m, [], problems, ok=False, requested=total, placeable=n, reroll_seed=reroll)
