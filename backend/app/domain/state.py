"""Campaign session state (GM-trusted) and the per-role views derived from it.

Coordinate space is part of every field name: *_mm = table space, *_map_px = map
(source image) space, *_px in ProjectionProfile = output device px.

Role views are the ONLY way state leaves the server for non-GM roles:
  gm      -> full SessionState
  display -> public_view()  (published scene, visible tokens, no story/events/regions)
  remote  -> remote_view()  (GM remote: stage, allowed events, blackout; no map data)
  player  -> player_view() in app.adventure.views (G1: public map + current adventure node, ADR-0008)
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

from app.adventure.model import AdventureState

ID = r"^[A-Za-z0-9_\-]{1,64}$"
HEX = r"^#[0-9a-fA-F]{6}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Vec(Strict):
    x: float = Field(allow_inf_nan=False, ge=-1e6, le=1e6)
    y: float = Field(allow_inf_nan=False, ge=-1e6, le=1e6)


def _full_output(w: int, h: int) -> list[Vec]:
    return [Vec(x=0, y=0), Vec(x=w, y=0), Vec(x=w, y=h), Vec(x=0, y=h)]


class ProjectionProfile(Strict):
    """Table (mm) -> projector (device px). Corners: TL, TR, BR, BL of the measured table rectangle."""

    id: str = "default"
    name: str = Field("Стол по умолчанию", max_length=80)
    table_w_mm: float = Field(900, gt=50, le=5000)
    table_h_mm: float = Field(500, gt=50, le=5000)
    output_w_px: int = Field(1920, ge=320, le=8192)
    output_h_px: int = Field(1080, ge=240, le=8192)
    corners_px: list[Vec] = Field(default_factory=lambda: _full_output(1920, 1080), min_length=4, max_length=4)
    # True only after a human measured the projected test pattern with a ruler.
    physically_verified: bool = False


class Grid(Strict):
    kind: Literal["square", "none"] = "square"
    map_cell_px: float = Field(70, gt=2, le=2000)
    origin_map_px: Vec = Field(default_factory=lambda: Vec(x=0, y=0))
    opacity: float = Field(0.5, ge=0, le=1)
    color: str = Field("#000000", pattern=HEX)
    snap: bool = True
    # "1 cell = 5 ft" — game units for the ruler; physical size comes from MapPlacement.cell_mm.
    units_per_cell: float = Field(5, gt=0, le=10000)
    unit_name: str = Field("фт", max_length=12)


class MapPlacement(Strict):
    scale_mode: Literal["true", "fit"] = "true"
    cell_mm: float = Field(25.4, gt=1, le=200)
    rotation: Literal[0, 90, 180, 270] = 0
    center_mm: Vec = Field(default_factory=lambda: Vec(x=450, y=250))
    anchor_map_px: Vec = Field(default_factory=lambda: Vec(x=0, y=0))


class Token(Strict):
    id: str = Field(pattern=ID)
    label: str = Field("", max_length=40)
    pos_map_px: Vec
    # Physical diameter at true scale (miniature base sizes 25/32/40 mm are common).
    size_mm: float = Field(25, ge=5, le=300)
    color: str = Field("#d94a4a", pattern=HEX)
    hidden: bool = False
    entity_ref: str | None = None  # library-bound campaigns: the set entity this token stands for


class Region(Strict):
    """Named rectangle in map space; GM-only, used by fog buttons and events."""

    id: str = Field(pattern=ID)
    name: str = Field(max_length=60)
    x_map_px: float = Field(allow_inf_nan=False)
    y_map_px: float = Field(allow_inf_nan=False)
    w_map_px: float = Field(gt=0, allow_inf_nan=False)
    h_map_px: float = Field(gt=0, allow_inf_nan=False)


class Fog(Strict):
    enabled: bool = True
    # Current mask version in table fog_masks (0 = none yet). Goes DOWN on undo and can be reused.
    version: int = 0
    # Monotonic change counter (bumped by every fog change, undo included): clients order and
    # cache-bust by this, never by `version`.
    rev: int = 0
    # rev of the last change that may have HIDDEN something (hide, reset, undo, load...). While
    # the current mask loads, a client may keep showing an older mask only if it is at least this
    # rev, i.e. everything since then only revealed: a hidden area never stays visible (A-06).
    closed_rev: int = 0


class Scene(Strict):
    id: str = Field(pattern=ID)
    name: str = Field(max_length=80)
    asset_id: str | None = None
    map_url: str | None = None
    library_ref: str | None = None  # A1: the library map this scene shows (pinned in content_lock)
    map_w_px: int = Field(gt=0, le=20000)
    map_h_px: int = Field(gt=0, le=20000)
    grid: Grid = Field(default_factory=Grid)
    placement: MapPlacement = Field(default_factory=MapPlacement)
    fog: Fog = Field(default_factory=Fog)
    tokens: dict[str, Token] = Field(default_factory=dict)
    regions: dict[str, Region] = Field(default_factory=dict)


# --- Story & events -------------------------------------------------------------

class ActRevealRegion(Strict):
    type: Literal["fog.reveal_region", "fog.hide_region"]
    scene_id: str
    region_id: str


class ActToken(Strict):
    type: Literal["token.show", "token.hide"]
    scene_id: str
    token_id: str


class ActPublish(Strict):
    """Explicitly allowed scene switch. Never lifts blackout."""

    type: Literal["scene.publish"]
    scene_id: str


class ActBlackout(Strict):
    """Only ON exists: no event can lift a blackout implicitly."""

    type: Literal["blackout.on"]


class ActFlag(Strict):
    type: Literal["flag.set"]
    name: str = Field(pattern=ID)
    value: bool | int | str


Action = Annotated[Union[ActRevealRegion, ActToken, ActPublish, ActBlackout, ActFlag], Field(discriminator="type")]


class EventDef(Strict):
    id: str = Field(pattern=ID)
    name: str = Field(max_length=80)
    scene_id: str | None = None  # None = global; otherwise available only while this scene is on the table
    beat_ids: list[str] = Field(default_factory=list, max_length=50)  # empty = any story beat
    actions: list[Action] = Field(min_length=1, max_length=20)
    one_shot: bool = True
    remote: bool = True  # visible/triggerable from the GM remote
    confirm: bool = False  # remote asks "are you sure?" before sending


class Beat(Strict):
    id: str = Field(pattern=ID)
    name: str = Field(max_length=80)
    next: list[str] = Field(default_factory=list, max_length=20)
    on_enter: list[str] = Field(default_factory=list, max_length=20)  # event ids, run in order


class Story(Strict):
    beats: list[Beat] = Field(default_factory=list, max_length=200)
    current_beat_id: str | None = None
    flags: dict[str, bool | int | str] = Field(default_factory=dict)


class DiceSettings(Strict):
    animate: bool = True
    duration_s: float = Field(8, ge=2, le=60)


class LockedAsset(Strict):
    """One library resource as pinned by a campaign (A1.5): exact pack version, hash, geometry."""

    pack: str
    version: str
    category: str
    sha256: str
    width_px: int | None = None
    height_px: int | None = None
    cell_px: int | None = None


class ContentLock(Strict):
    """What a library-bound campaign may use, pinned at its start (night slice, A1.5 + N3/N4).

    Present only in campaigns started from a table set or a user scenario; ordinary M1/G1
    campaigns have none and behave exactly as before. Saves carry it with the snapshot."""

    source: str = Field(max_length=200)  # "tableset:<id>@<n>" | "scenario:<id>"
    packs: dict[str, str] = Field(default_factory=dict)
    assets: dict[str, LockedAsset] = Field(default_factory=dict)
    allowed_maps: list[str] = Field(default_factory=list, max_length=500)  # refs usable for scenes
    allowed_entities: list[str] = Field(default_factory=list, max_length=2000)  # refs usable for tokens
    blind: bool = False  # N5: generated "surprise" adventure — client surfaces get the blind GM view


class RulesProfile(Strict):
    """Follow-up E4: a small versioned policy over the actions the engine already supports — no
    script, no new mechanics. Copied into the session when the campaign is created."""
    id: str = Field(pattern=ID)
    version: int = Field(ge=1, le=1000)
    checks: Literal["digital", "physical", "mixed"] = "digital"  # who rolls the 2d6 of a G1 check
    roll_entry: list[Literal["actor", "gm"]] = Field(default_factory=lambda: ["actor"], min_length=1, max_length=2)
    actions: Literal["auto", "gm_approval"] = "auto"  # player choices applied at once / after the GM
    requires_gm: bool = False
    with_gm: bool = False  # session parameter: the campaign was created as a game with a GM


class PendingRoll(Strict):
    """A G1 check waiting for dice (physical/mixed profile). Bonus and DC are the server's; the
    client only ever sends the two raw faces for exactly this roll_id."""
    roll_id: str = Field(pattern=ID)
    node_id: str = Field(max_length=64)
    choice_id: str = Field(max_length=64)
    hero_id: str = Field(max_length=64)
    label: str = Field(max_length=120)
    stat: str = Field(max_length=16)
    bonus: int = Field(ge=-20, le=20)
    dc: int = Field(ge=0, le=40)
    created_revision: int = Field(ge=0)
    by: str = Field(max_length=80)  # who made the choice (principal name)


class PlayerRequest(Strict):
    """A player's request to the GM (gm_approval profile): one supported action or an inert line of
    text. Text is shown as text and never parsed into commands."""
    id: str = Field(pattern=ID)
    kind: Literal["action", "narrative"]
    hero_id: str | None = Field(None, max_length=64)
    by: str = Field(max_length=80)
    by_device: str | None = Field(None, max_length=64)  # hero seat device id: who may see the status
    action: dict | None = None  # {"type": "adv.choose", "node_id", "choice_id", "hero_id"} (validated)
    text: str | None = Field(None, max_length=280)
    node_id: str | None = Field(None, max_length=64)
    status: Literal["pending", "accepted", "rejected", "clarify"] = "pending"
    note: str | None = Field(None, max_length=280)
    created_revision: int = Field(ge=0)
    resolved_revision: int | None = None


class SessionState(Strict):
    name: str = Field("Кампания", max_length=80)
    revision: int = 0
    # Persisted server flag: the display stays dark until explicitly lifted.
    blackout: bool = True
    test_pattern: bool = False
    # The ACTIVE hardware profile, injected on every load (app.services.hardware). Since schema 3
    # it is never stored in a snapshot or a save (snapshot_json); old snapshots that still carry
    # one are read, and their copy is ignored.
    projection: ProjectionProfile = Field(default_factory=ProjectionProfile)
    scenes: dict[str, Scene] = Field(default_factory=dict)
    working_scene_id: str | None = None
    published_scene_id: str | None = None
    story: Story = Field(default_factory=Story)
    events: list[EventDef] = Field(default_factory=list, max_length=500)
    executed: dict[str, str] = Field(default_factory=dict)  # one-shot event id -> execution id
    dice: DiceSettings = Field(default_factory=DiceSettings)
    adventure: AdventureState | None = None  # G1: progress of a built-in adventure (ADR-0008)
    # Highest fog rev ever issued in this campaign, kept across save loads: a scene restored
    # from a save must never reuse a (scene, rev) pair a client may have cached (audit G1-07).
    fog_rev_floor: int = Field(0, ge=0)
    # Library-bound campaigns only (table sets, user scenarios): pinned resources and the allow-list.
    content_lock: ContentLock | None = None
    # Follow-up E3: a paused session refuses new player ACTIONS (choose/use/give/recover); saving,
    # loading by the PC, pairing and the projector keep working. Set by the PC or the host phone.
    paused: bool = False
    # Follow-up E4: the rules profile pinned at creation (a snapshot, never re-read from the
    # registry), the one check waiting for physical dice and the players' requests to the GM.
    # None / empty = the behaviour every campaign had before (digital dice, actions applied at once).
    rules: RulesProfile | None = None
    pending_roll: PendingRoll | None = None
    requests: list[PlayerRequest] = Field(default_factory=list, max_length=40)


def snapshot_json(s: SessionState) -> str:
    """What is persisted for a campaign or a save: everything but the room's calibration."""
    return s.model_dump_json(exclude={"projection"})


# --- Role views -----------------------------------------------------------------

class PublicScene(Strict):
    id: str
    map_url: str | None
    map_w_px: int
    map_h_px: int
    grid: Grid
    placement: MapPlacement
    fog: Fog
    tokens: list[Token]


class PublicState(Strict):
    """Everything the projector may know — and nothing else."""

    revision: int
    blackout: bool
    test_pattern: bool
    projection: ProjectionProfile
    scene: PublicScene | None
    dice: DiceSettings


def public_view(s: SessionState) -> PublicState:
    scene = None
    if not s.blackout and s.published_scene_id is not None and s.published_scene_id in s.scenes:
        sc = s.scenes[s.published_scene_id]
        scene = PublicScene(
            id=sc.id, map_url=sc.map_url, map_w_px=sc.map_w_px, map_h_px=sc.map_h_px,
            grid=sc.grid, placement=sc.placement, fog=sc.fog,
            # entity refs stay on the GM side: a ref can name what the players have not met yet
            tokens=[t.model_copy(update={"entity_ref": None}) for t in sc.tokens.values() if not t.hidden],
        )
    return PublicState(
        revision=s.revision, blackout=s.blackout, test_pattern=s.test_pattern and not s.blackout,
        projection=s.projection, scene=scene, dice=s.dice,
    )


def event_consequential(e: EventDef) -> bool:
    return any(a.type in ("scene.publish", "fog.reveal_region", "token.show") for a in e.actions)


def event_status(s: SessionState, e: EventDef) -> Literal["available", "done", "unavailable"]:
    if e.one_shot and e.id in s.executed:
        return "done"
    if e.scene_id is not None and e.scene_id != s.published_scene_id:
        return "unavailable"
    if e.beat_ids and s.story.current_beat_id not in e.beat_ids:
        return "unavailable"
    return "available"


def beat_by_id(s: SessionState, beat_id: str | None) -> Beat | None:
    return next((b for b in s.story.beats if b.id == beat_id), None)


class RemoteEvent(Strict):
    id: str
    name: str
    status: Literal["available", "done", "unavailable"]
    confirm: bool
    consequential: bool


class RemoteBeat(Strict):
    id: str
    name: str


class RemoteState(Strict):
    """GM remote (phone): controls only — no map, fog, tokens, regions or hidden events."""

    revision: int
    campaign: str
    blackout: bool
    published_scene: str | None
    current_beat: RemoteBeat | None
    transitions: list[RemoteBeat]
    events: list[RemoteEvent]


def remote_view(s: SessionState) -> RemoteState:
    cur = beat_by_id(s, s.story.current_beat_id)
    names = {b.id: b.name for b in s.story.beats}
    pub = s.scenes.get(s.published_scene_id) if s.published_scene_id else None
    return RemoteState(
        revision=s.revision,
        campaign=s.name,
        blackout=s.blackout,
        published_scene=pub.name if pub else None,
        current_beat=RemoteBeat(id=cur.id, name=cur.name) if cur else None,
        transitions=[RemoteBeat(id=b, name=names.get(b, b)) for b in (cur.next if cur else [])],
        events=[
            RemoteEvent(id=e.id, name=e.name, status=event_status(s, e), confirm=e.confirm,
                        consequential=event_consequential(e))
            for e in s.events if e.remote
        ],
    )


BLIND_HIDDEN = "Скрыто до раскрытия"


def gm_view(s: SessionState) -> dict:
    """What the GM surfaces (REST /state, WS snapshots, conflict snapshots) receive.

    Ordinary campaigns: the full state, as before. Blind campaigns (N5): only what is already on
    the table — the published scene, the adventure's past/current state — and no list of the maps,
    regions, pinned refs or anything else of the scenario still ahead. This protects client
    surfaces and casual viewing; the local owner can still read the database (trusted host)."""
    data = s.model_dump(mode="json")
    if s.content_lock is None or not s.content_lock.blind:
        return data
    keep = {s.published_scene_id} - {None}
    data["scenes"] = {k: v for k, v in data["scenes"].items() if k in keep}
    data["working_scene_id"] = s.published_scene_id
    data["content_lock"] = {"source": "blind", "blind": True}
    data["blind"] = True
    return data
