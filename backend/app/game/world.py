"""Prepared maps and campaigns (rules v2, ADR-0012 levels 2–3).

MapDef      — reusable space: grid, static blocked mask, entry/exit points, regions,
              base objects. No story.
Campaign    — draft: chosen map *instances* (scenes), transitions, story layer
              (narrative points, triggers, quests, events, dialogues), party rules.
CampaignVersion — immutable locally published result: campaign + resolved
              concrete contents + pinned definitions + ruleset id + seed + report.

Only models and pure geometry helpers live here; filling/placement/validation
are in fill.py / validate.py, play state in state.py.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_serializer, model_validator

from app.game.catalog import ASSET_ID, DEF_ID, Condition, Op, Strict

LOCAL_ID = r"^[a-z0-9][a-z0-9_.\-]{0,63}$"
MAX_GRID = 200


class Grid(Strict):
    cols: int = Field(ge=1, le=MAX_GRID)
    rows: int = Field(ge=1, le=MAX_GRID)
    cell_px: float = Field(gt=0, le=1000)          # size of one cell in the background image
    origin_x_px: float = Field(default=0, ge=-10000, le=10000)
    origin_y_px: float = Field(default=0, ge=-10000, le=10000)


class Cell(Strict):
    x: int = Field(ge=0, lt=MAX_GRID)
    y: int = Field(ge=0, lt=MAX_GRID)


class Rect(Strict):
    x: int = Field(ge=0, lt=MAX_GRID)
    y: int = Field(ge=0, lt=MAX_GRID)
    w: int = Field(ge=1, le=MAX_GRID)
    h: int = Field(ge=1, le=MAX_GRID)

    def cells(self) -> list[tuple[int, int]]:
        return [(x, y) for y in range(self.y, self.y + self.h) for x in range(self.x, self.x + self.w)]


class Point(Strict):
    id: str = Field(pattern=LOCAL_ID)
    kind: Literal["entry", "exit", "spawn"]
    cell: Cell | None = None                        # None only on a no-grid scene


class Region(Strict):
    id: str = Field(pattern=LOCAL_ID)
    purpose: Literal["placement", "area"]           # placement = desired area for a kind/group; area = trigger/narrative/quest zone
    rects: list[Rect] = Field(min_length=1)
    kinds: list[str] = Field(default_factory=list)  # for placement: definition kinds/subtypes preferred here
    groups: list[str] = Field(default_factory=list)


class Placement(Strict):
    """A concrete object/character instance on a map or scene."""
    id: str = Field(pattern=LOCAL_ID)               # instance id, unique within the scene
    ref: str = Field(pattern=DEF_ID)                # library definition id
    cell: Cell | None = None
    state: str | None = None                        # initial state override (must be a declared state)
    pinned: bool = False                            # regeneration never touches pinned placements
    open_group: str | None = Field(default=None, pattern=DEF_ID)    # campaign-specific override of the door's group
    contents: list[str] = Field(default_factory=list)               # resolved container contents (def ids)
    hidden: bool = False                            # not shown to players until revealed


class MapStoryPoint(Strict):
    """Optional «точка рассказа» of a reusable library map (D4 v3). Not played from the map itself: when the map
    is attached to a campaign, the Workshop copies each point into the new scene's narrative (its text into the
    campaign texts); afterwards the template and every scene are edited independently."""
    id: str = Field(pattern=LOCAL_ID)
    name: str = Field(default="", max_length=80)
    text: str = Field(default="", max_length=4000)
    area: list[Rect] = Field(default_factory=list)
    who: Literal["any", "n", "all"] = "any"
    n: int = Field(default=1, ge=1, le=8)
    repeat: bool = False
    audio: str | None = Field(default=None, pattern=ASSET_ID)


class MapDef(Strict):
    id: str = Field(pattern=DEF_ID)
    version: int = Field(default=1, ge=1)
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=2000)
    image: str | None = Field(default=None, pattern=ASSET_ID)
    grid: Grid | None = None                        # None = no-grid scene (structural checks only)
    blocked: list[str] = Field(default_factory=list)  # rows of '.' (free) / '#' (blocked); static movement+placement mask
    points: list[Point] = Field(default_factory=list)
    regions: list[Region] = Field(default_factory=list)
    objects: list[Placement] = Field(default_factory=list)   # base objects (no story binding)
    tags: list[str] = Field(default_factory=list)
    setting: str = "fantasy"
    atmosphere: list[str] = Field(default_factory=list)      # asset ids (music/ambience)
    story_points: list[MapStoryPoint] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def _omit_empty_story(self, handler):
        # maps without story points serialize exactly as before the field existed: stored map versions and
        # published campaign hashes do not change, so the built-in content upgrade publishes nothing new
        d = handler(self)
        if isinstance(d, dict) and not d.get("story_points"):
            d.pop("story_points", None)
        return d

    @model_validator(mode="after")
    def _mask(self) -> "MapDef":
        # audit F12: id uniqueness does not depend on the grid — a no-grid map with two points/regions/objects/story
        # points of one id is as ambiguous for transitions, triggers and placements as a grid map
        if len({sp.id for sp in self.story_points}) != len(self.story_points):
            raise ValueError("duplicate story point ids in map")
        ids = [p.id for p in self.points] + [r.id for r in self.regions] + [o.id for o in self.objects]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate local ids in map")
        if self.grid is None:
            if self.blocked:
                raise ValueError("a no-grid map has no mask")
            return self
        if len(self.blocked) != self.grid.rows or any(len(r) != self.grid.cols for r in self.blocked):
            raise ValueError("blocked mask must be rows x cols")
        if any(set(r) - {".", "#"} for r in self.blocked):
            raise ValueError("blocked mask uses only '.' and '#'")
        for c in [p.cell for p in self.points] + [o.cell for o in self.objects]:
            if c is not None and (c.x >= self.grid.cols or c.y >= self.grid.rows):
                raise ValueError("cell outside the grid")
        for sp in self.story_points:
            if any(r.x + r.w > self.grid.cols or r.y + r.h > self.grid.rows for r in sp.area):
                raise ValueError("story point area outside the grid")
        return self

    def is_blocked(self, x: int, y: int) -> bool:
        if self.grid is None:
            return False
        if not (0 <= x < self.grid.cols and 0 <= y < self.grid.rows):
            return True
        return self.blocked[y][x] == "#"

    def free_cells(self) -> int:
        return sum(r.count(".") for r in self.blocked) if self.grid else 0


# ------------------------------------------------------------------ campaign layer

class NarrativePoint(Strict):
    id: str = Field(pattern=LOCAL_ID)
    name: str = Field(default="", max_length=80)    # the author's own name of the point (Workshop only)
    area: list[Rect] = Field(default_factory=list)  # empty on no-grid scenes -> activates on scene entry
    who: Literal["any", "n", "all"] = "any"
    n: int = Field(default=1, ge=1, le=8)
    text_id: str = Field(pattern=r"^[a-z0-9_.\-]{1,96}$")
    audio: str | None = Field(default=None, pattern=ASSET_ID)
    repeat: bool = False


class Trigger(Strict):
    id: str = Field(pattern=LOCAL_ID)
    source: Literal["area", "object", "scene_enter", "turn", "round", "flag", "quest", "dialogue"]
    object_id: str | None = None                    # placement id for source=object
    area: list[Rect] = Field(default_factory=list)
    condition: Condition = Field(default_factory=Condition)
    ops: list[Op] = Field(min_length=1)
    once: bool = True
    order: int = Field(default=0, ge=-100, le=100)  # deterministic order when several fire together


class EventPool(Strict):
    id: str = Field(pattern=LOCAL_ID)
    events: list[str] = Field(default_factory=list)  # event def ids (resolved, shuffled order fixed at publish)
    groups: list[str] = Field(default_factory=list)  # event_pool groups to resolve from
    size: int = Field(default=0, ge=0, le=200)       # desired resolved size when drawing from groups
    frequency: Literal["turn", "round"] = "round"
    # a rare meeting of one place: every check has this very chance instead of the curve of the impact, a check that
    # fails leaves the event waiting for the next one, a one-shot event comes at most once, and no check is made in a
    # fight (left out of the dump when empty: published hashes stay the same)
    chance: float | None = Field(default=None, gt=0, le=1, exclude_if=lambda v: v is None)


class Scene(Strict):
    id: str = Field(pattern=LOCAL_ID)               # scene instance id (two instances of one map = two scenes)
    map_id: str = Field(pattern=DEF_ID)
    map_version: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=80)
    role: Literal["start", "transit", "encounter", "story", "free", "terminal"] = "free"
    placements: list[Placement] = Field(default_factory=list)   # campaign placements on top of the map's base objects
    narrative: list[NarrativePoint] = Field(default_factory=list)
    triggers: list[Trigger] = Field(default_factory=list)
    event_pool: EventPool | None = None
    atmosphere: list[str] = Field(default_factory=list)
    # 0.3.0 rework §8: a light, purely cosmetic effect drawn over the map (public; no rule reads it)
    ambience: list[Literal["mist", "smoke", "embers", "dust", "wind", "rain", "snow"]] = Field(default_factory=list, max_length=2)
    outcome: Literal["victory", "defeat", "neutral"] | None = None   # terminal scene outcome
    # 0.3.2 D0 book: an artistic illustration of this scene for the menu's preview of a save standing in it — a media
    # asset of kind "illustration", never the map background. Left out of the dump when empty (content hashes unchanged).
    illustration: str | None = Field(default=None, pattern=ASSET_ID, exclude_if=lambda v: v is None)


class Transition(Strict):
    id: str = Field(pattern=LOCAL_ID)
    from_scene: str = Field(pattern=LOCAL_ID)
    from_point: str = Field(pattern=LOCAL_ID)       # exit point id on the source map
    to_scene: str = Field(pattern=LOCAL_ID)
    to_point: str = Field(pattern=LOCAL_ID)         # entry point id on the target map
    condition: Condition = Field(default_factory=Condition)
    two_way: bool = True
    activation: Literal["confirm", "auto"] = "confirm"


class QuestBinding(Strict):
    quest: str = Field(pattern=DEF_ID)
    assigned_to: Literal["party", "hero_slot"] = "party"
    hero_slot: int | None = Field(default=None, ge=0, le=7)    # secret motive of the n-th hero
    scene: str | None = None


class PartyRules(Strict):
    min_heroes: int = Field(default=1, ge=1, le=8)
    max_heroes: int = Field(default=2, ge=1, le=8)
    allowed_classes: list[str] = Field(default_factory=list)   # empty = any supported class
    class_limits: dict[str, int] = Field(default_factory=dict)
    hero_templates: list[str] = Field(default_factory=list)
    modes: list[Literal["gm", "no_gm", "solo"]] = Field(default_factory=lambda: ["gm", "no_gm", "solo"])
    death_modes: list[Literal["permadeath", "lenient"]] = Field(default_factory=lambda: ["permadeath", "lenient"])

    @model_validator(mode="after")
    def _range(self) -> "PartyRules":
        if self.min_heroes > self.max_heroes:
            raise ValueError("min_heroes > max_heroes")
        return self


class Campaign(Strict):
    id: str = Field(pattern=DEF_ID)
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=4000)
    premise: str = Field(default="", max_length=4000)          # public opening
    setting: str = "fantasy"
    sets: list[str] = Field(default_factory=list)
    kind: Literal["story", "free_table"] = "story"
    prep: Literal["manual", "procedural", "hybrid", "ai"] = "manual"
    ruleset: str = "candidate-1"
    duration: Literal["short", "medium", "long"] = "short"
    party: PartyRules = Field(default_factory=PartyRules)
    scenes: list[Scene] = Field(default_factory=list)
    transitions: list[Transition] = Field(default_factory=list)
    start_scene: str | None = None
    start_point: str | None = None
    quests: list[QuestBinding] = Field(default_factory=list)
    global_events: EventPool | None = None
    texts: dict[str, str] = Field(default_factory=dict)        # text_id -> text (narration, endings)
    seed: int = 0
    tags: list[str] = Field(default_factory=list)
    # 0.3.2 D0 book / launch card: the campaign's cover — a media asset of kind "illustration" (never a map background,
    # minimap or board snapshot). Left out of the dump when empty, so the content hash of a campaign without one is the
    # same as before the field existed.
    cover: str | None = Field(default=None, pattern=ASSET_ID, exclude_if=lambda v: v is None)


class Issue(Strict):
    level: Literal["error", "warning", "ok"]
    code: str
    message: str
    scene: str | None = None
    ref: str | None = None          # placement / definition / transition id to open in the editor


class CampaignVersion(Strict):
    campaign_id: str
    version: int = Field(ge=1)
    campaign: Campaign              # resolved: contents filled, pools shuffled, ids concrete
    maps: dict[str, MapDef]         # "<id>@<version>" -> map snapshot
    defs: dict[str, dict]           # pinned definition snapshots by id (JSON)
    ruleset: str
    ruleset_version: int
    seed: int
    content_hash: str
    # D06: the exact numbers the version was published with (None only in versions published before the snapshot)
    ruleset_snapshot: dict | None = None
    ruleset_hash: str | None = None
    issues: list[Issue] = Field(default_factory=list)
