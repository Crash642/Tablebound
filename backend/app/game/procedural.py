"""Deterministic procedural adventures: templates + corpus groups -> a published campaign version or an
anonymised refusal.

``build(request)`` is pure: the same request (seed included) and catalog give the same content hash.

Steps
1. check the request against the template (rooms, doors, encounters, containers); impossible -> refusal;
2. map: ``testmaps.rooms_chain`` (rooms joined by 1-cell doorways) + a no-grid ending scene;
3. doors: the template's key-only grate on ``locked_doors`` doorways chosen by the seed, each bound to one of
   the theme's corpus open groups (keys are ordinary corpus keys that the fill may draw);
4. MANDATORY dependencies first: ``fill_campaign(reserve_deps=True)`` puts every key in the part of the map
   reachable before its door; only then the optional requests (encounters, containers) are placed;
5. every requested object must really be placed (capacity / placement refusals make the request impossible);
6. ``publish_campaign`` fills container contents and event pools, validates (published=True) and freezes it.

Refusals never leak hidden content when ``blind=True`` (the default): messages come from a fixed table,
scenes are numbered, references dropped.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Literal

from app.game import rules as rules_mod
from app.game import testmaps
from app.game.catalog import Catalog, GroupDef, Interaction, WorldObjectDef
from app.game.fill import GroupRequest, fill_campaign
from app.game.publish import PublishRefused, publish_campaign
from app.game.validate import BLIND_TEXT
from app.game.world import Campaign, CampaignVersion, Issue, MapDef, PartyRules, Placement, Point, Scene, Transition

# ------------------------------------------------------------------------------ templates

GRATE_ID = "proc.door.key_grate"
CONTAINERS_ID = "proc.group.containers"


def template_defs() -> list:
    """Definitions owned by the generator (not campaign-bound, never drawn by random fills on their own)."""
    grate = WorldObjectDef(
        id=GRATE_ID, kind="world_object", subtype="door", name="Решётка с врезным замком (шаблон генератора)",
        description="Тяжёлая решётка: без ключа не поднять.", origin="builtin",
        states=["locked", "closed", "open"], initial_state="locked",
        blocks_movement={"locked": True, "closed": True, "open": False},
        interactions=[Interaction(action="unlock", open_group="group.open.old", from_states=["locked"], to_state="open"),
                      Interaction(action="open", from_states=["closed"], to_state="open"),
                      Interaction(action="close", from_states=["open"], to_state="closed")])
    containers = GroupDef(id=CONTAINERS_ID, kind="group", purpose="loot", name="Тайники генератора приключений",
                          members=["world_object.container.chest", "world_object.container.crate"], origin="builtin")
    return [grate, containers]


@dataclass(frozen=True)
class Theme:
    encounters: str
    events: tuple[str, ...]
    key_groups: tuple[str, ...]
    tags: tuple[str, ...]
    name: str


THEMES: dict[str, Theme] = {
    "dungeon": Theme("group.encounter.dungeon", ("group.events.negative_dungeon", "group.events.neutral_dungeon"),
                     ("group.open.old", "group.open.iron", "group.open.copper"), ("dungeon",), "Подземелье"),
    "crypt": Theme("group.encounter.crypt", ("group.events.negative_crypt", "group.events.neutral_crypt"),
                   ("group.open.crypt", "group.open.old", "group.open.cell"), ("crypt",), "Склеп"),
}

MAX_ROOMS = 5


@dataclass(frozen=True)
class ProceduralRequest:
    seed: int
    theme: str = "dungeon"
    rooms: int = 3
    locked_doors: int = 1
    encounters: int = 1
    containers: int = 1
    min_heroes: int = 1
    max_heroes: int = 2
    blind: bool = True


@dataclass
class ProceduralResult:
    ok: bool
    version: CampaignVersion | None
    issues: list[Issue] = field(default_factory=list)
    status: Literal["published", "refused"] = "refused"


# ------------------------------------------------------------------------------ helpers

REQUEST_TEXT = {
    "request_impossible": "The requested adventure cannot be built with these settings.",
    "request_unsatisfiable": "Not everything requested fits into the generated adventure.",
    "theme_unknown": "The requested theme is not available.",
}
GENERIC = "A generated part of the adventure could not be completed."


def _anon(issues: list[Issue], order: dict[str, int], blind: bool) -> list[Issue]:
    if not blind:
        return issues
    out = []
    for i in issues:
        msg = REQUEST_TEXT.get(i.code) or BLIND_TEXT.get(i.code) or {
            "error": GENERIC, "warning": f"A check of type '{i.code}' reported a note."}.get(i.level, f"Check '{i.code}' passed.")
        out.append(Issue(level=i.level, code=i.code, message=msg,
                         scene=f"scene-{order[i.scene]}" if i.scene in order else None, ref=None))
    return out


def _refuse(code: str, message: str, blind: bool) -> ProceduralResult:
    return ProceduralResult(False, None, _anon([Issue(level="error", code=code, message=message)], {}, blind))


def catalog_with_templates(base: Catalog) -> Catalog:
    defs = dict(base.defs)
    for d in template_defs():
        defs.setdefault(d.id, d)
    return Catalog(defs=defs)


def _rooms_map(req: ProceduralRequest, theme: Theme) -> tuple[MapDef, list[tuple[int, int]]]:
    m, doorways = testmaps.rooms_chain(req.seed, rooms=req.rooms, room_w=8, room_h=6)
    m = m.model_copy(update={"id": f"proc.map.{req.seed % 1_000_000}.{req.rooms}",
                             "name": f"{theme.name}: {req.rooms} комн.",
                             "description": "Сгенерированная цепочка комнат.",
                             "tags": ["procedural", *theme.tags]})
    return m, doorways


# ------------------------------------------------------------------------------ public

def build(req: ProceduralRequest, base: Catalog) -> ProceduralResult:
    """Build and publish one adventure, or refuse (anonymised when ``req.blind``)."""
    theme = THEMES.get(req.theme)
    if theme is None:
        return _refuse("theme_unknown", f"unknown theme '{req.theme}'", req.blind)
    if not (2 <= req.rooms <= MAX_ROOMS) or not (0 <= req.locked_doors <= req.rooms - 1) \
            or not (0 <= req.encounters <= 10) or not (0 <= req.containers <= 10) \
            or not (1 <= req.min_heroes <= req.max_heroes <= 8):
        return _refuse("request_impossible",
                       f"rooms 2..{MAX_ROOMS}, locked doors 0..rooms-1, encounters/containers 0..10", req.blind)
    cat = catalog_with_templates(base)
    rng = random.Random(f"procedural:{req.theme}:{req.seed}")
    m, doorways = _rooms_map(req, theme)
    end_map = MapDef(id=f"proc.map.{req.seed % 1_000_000}.end", name="Выход на поверхность",
                     points=[Point(id="arrival", kind="entry")], tags=["procedural"])
    maps = {f"{m.id}@1": m, f"{end_map.id}@1": end_map}

    placements: list[Placement] = []
    chosen = sorted(rng.sample(range(len(doorways)), req.locked_doors))
    for n, k in enumerate(chosen):
        x, y = doorways[k]
        placements.append(Placement(id=f"door{n + 1}", ref=GRATE_ID, cell={"x": x, "y": y}, pinned=True,
                                    open_group=theme.key_groups[n % len(theme.key_groups)]))
    scene = Scene(id="rooms", map_id=m.id, map_version=1, name=theme.name, role="start", placements=placements,
                  event_pool={"id": "depths", "groups": list(theme.events), "size": 4, "frequency": "round"})
    end = Scene(id="surface", map_id=end_map.id, map_version=1, name="Выход на поверхность", role="terminal",
                outcome="victory", narrative=[{"id": "out", "text_id": "proc.out"}])
    campaign = Campaign(
        id=f"proc.{req.theme}.{req.seed % 1_000_000}", name=f"{theme.name} №{req.seed % 1_000_000}",
        description="Сгенерированное приключение.", kind="story", prep="procedural", seed=req.seed,
        party=_party(cat, req), scenes=[scene, end], start_scene="rooms", start_point="entry",
        transitions=[Transition(id="out", from_scene="rooms", from_point="exit", to_scene="surface",
                                to_point="arrival", two_way=False)],
        texts={"proc.out": "Вы выбираетесь наружу. Свежий воздух кажется сладким."},
        tags=["procedural", req.theme])
    order = {s.id: i + 1 for i, s in enumerate(campaign.scenes)}
    rs = rules_mod.load(campaign.ruleset)

    requests = []
    room_ids = [r.id for r in m.regions]
    for k in range(req.encounters):                     # never in the entry room
        requests.append(GroupRequest("rooms", theme.encounters, 1, room_ids[1 + k % (len(room_ids) - 1)]))
    for k in range(req.containers):
        requests.append(GroupRequest("rooms", CONTAINERS_ID, 1, room_ids[(k + 1) % len(room_ids)]))
    res = fill_campaign(campaign, maps, cat, seed=req.seed, requests=requests, ruleset=rs, reserve_deps=True)
    errors = [i for i in res.issues if i.level == "error"]
    if errors:
        return ProceduralResult(False, None, _anon(errors, order, req.blind))
    placed = [p for p in res.campaign.scenes[0].placements if p.id.startswith("gen-")]
    if len(placed) < req.encounters + req.containers:
        refused = [i for i in res.issues if i.code in ("capacity_refused", "placement_refused", "empty_pool")]
        return ProceduralResult(False, None, _anon(
            [Issue(level="error", code="request_unsatisfiable",
                   message=f"{len(placed)} of {req.encounters + req.containers} requested objects fit")]
            + [i.model_copy(update={"level": "error"}) for i in refused], order, req.blind))
    try:
        v = publish_campaign(res.campaign, maps, cat, seed=req.seed, ruleset=rs, blind=req.blind)
    except PublishRefused as e:
        return ProceduralResult(False, None, _anon([i for i in e.issues if i.level == "error"], order, req.blind))
    return ProceduralResult(True, v, _anon(list(v.issues), order, req.blind), "published")


def _party(cat: Catalog, req: ProceduralRequest) -> PartyRules:
    classes = sorted(d.id for d in cat.defs.values() if d.kind == "class" and d.status == "supported")
    templates = sorted(d.id for d in cat.defs.values() if d.kind == "hero_template" and d.status == "supported")
    return PartyRules(min_heroes=req.min_heroes, max_heroes=req.max_heroes, allowed_classes=classes,
                      hero_templates=templates)
