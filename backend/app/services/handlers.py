"""All M1 command handlers. Each mutates a deep copy of the state; raising Rejected
discards the copy and every side-table write of the command (see CommandService)."""

from __future__ import annotations

import functools
from dataclasses import replace
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.demo import DEMO_MAPS
from app.domain import fog
from app.domain.dice import ManualRoll, RollRequest, RollResult, roll_values
from app.domain.geometry import QuadError, projection_matrix
from app.domain.state import (
    ID, Beat, DiceSettings, EventDef, Grid, MapPlacement, ProjectionProfile, Region, Scene, SessionState, Token,
    Vec, event_status,
)
from app.services import hardware
from app.services.commands import Ctx, Handler, Live, Rejected, Spec, new_id
from app.storage.db import AssetRow, DiceRollRow, EventExecutionRow, utcnow

GM_ONLY = frozenset({"gm"})
GM_REMOTE = frozenset({"gm", "remote"})


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Flag(_P):
    on: bool


class Name(_P):
    name: str = Field(min_length=1, max_length=80)


class SceneRef(_P):
    scene_id: str


def _scene(s: SessionState, scene_id: str) -> Scene:
    sc = s.scenes.get(scene_id)
    if sc is None:
        raise Rejected("unknown_scene", "Сцена не найдена")
    return sc


# --- campaign / projection ------------------------------------------------------

def campaign_rename(ctx: Ctx, s: SessionState, p: Name) -> None:
    s.name = p.name.strip()


def _check_profile(p: ProjectionProfile) -> None:
    try:
        projection_matrix(p.table_w_mm, p.table_h_mm, p.output_w_px, p.output_h_px, [(c.x, c.y) for c in p.corners_px])
    except QuadError as e:
        raise Rejected(f"quad_{e.code}", "Неверные углы калибровки; сохранённый профиль не изменён") from e


# Calibration commands change the ACTIVE hardware profile (G0.3): a profile row in
# projection_profiles, never the campaign snapshot. The profile is shared by every campaign that
# refers to it. The command still bumps the campaign revision so open screens get the new view.

def projection_set(ctx: Ctx, s: SessionState, p: ProjectionProfile) -> None:
    _check_profile(p)
    cur = s.projection
    changed = not hardware.same_geometry(p, cur)
    # Any geometric change invalidates a ruler check; the client cannot claim verification here.
    p.physically_verified = False if changed else cur.physically_verified
    p.id = cur.id  # edits the active profile; "save as" is projection.save_profile
    hardware.store(ctx.db, p)
    s.projection = p


class Verified(_P):
    verified: bool


def projection_mark_verified(ctx: Ctx, s: SessionState, p: Verified) -> None:
    s.projection.physically_verified = p.verified
    hardware.store(ctx.db, s.projection)


def _activate(ctx: Ctx, s: SessionState, prof: ProjectionProfile) -> None:
    """An explicit choice in this campaign: it becomes the active profile and the campaign's own."""
    hardware.link_campaign(ctx.db, ctx.session_id, prof.id)
    ctx.on_commit.append(lambda: ctx.hw.set_active(prof.id))
    s.projection = prof


def projection_save_profile(ctx: Ctx, s: SessionState, p: Name) -> None:
    pid = s.projection.id if s.projection.id != hardware.BUILTIN_ID else new_id()[:12]
    prof = s.projection.model_copy(update={"id": pid, "name": p.name.strip()})
    hardware.store(ctx.db, prof)
    _activate(ctx, s, prof)
    ctx.data["profile_id"] = pid


class ProfileRef(_P):
    profile_id: str = Field(pattern=ID)


def projection_load_profile(ctx: Ctx, s: SessionState, p: ProfileRef) -> None:
    prof = hardware.get(ctx.db, p.profile_id)
    if prof is None:
        raise Rejected("unknown_profile", "Профиль не найден")
    _check_profile(prof)
    _activate(ctx, s, prof)


def blackout_set(ctx: Ctx, s: SessionState, p: Flag) -> None:
    s.blackout = p.on


def test_pattern_set(ctx: Ctx, s: SessionState, p: Flag) -> None:
    s.test_pattern = p.on


# --- scenes -----------------------------------------------------------------------

class SceneCreate(_P):
    name: str = Field(min_length=1, max_length=80)
    asset_id: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    demo: str | None = None
    library_ref: str | None = Field(None, max_length=140)  # A1: map from the library, by ref only
    map_cell_px: float | None = Field(None, gt=2, le=2000)


def _library_map(s: SessionState, ref: str) -> tuple[str, int, int, int]:
    """A library map for a scene: only in a library-bound campaign, only an allowed ref, only the
    pinned version (A1.5). The URL is opaque (content hash): no pack, asset name or path leaks."""
    lock = s.content_lock
    if lock is None:
        raise Rejected("library_requires_lock", "Карты библиотеки — только в кампании набора или сценария")
    if ref not in lock.allowed_maps or ref not in lock.assets:
        raise Rejected("not_in_set", "Этой карты нет в наборе кампании")
    pin = lock.assets[ref]
    if pin.category != "map" or not (pin.width_px and pin.height_px and pin.cell_px):
        raise Rejected("not_a_map", "Ресурс не карта")
    if ref.startswith("tb.core:"):
        from app.library import registry
        a = registry.current().get(ref) if registry.current() else None
        if a is None or a.sha256 != pin.sha256:
            raise Rejected("map_unavailable", "Закреплённая версия карты недоступна")
        return a.url(), pin.width_px, pin.height_px, pin.cell_px
    from app.library import registry
    lib = registry.current()
    if lib is None or lib.locked(lock, ref) is None:
        raise Rejected("map_unavailable", "Закреплённая версия карты недоступна")
    return f"/api/library/blob/{pin.sha256}", pin.width_px, pin.height_px, pin.cell_px


def make_scene(ctx: Ctx, s: SessionState, p: SceneCreate, scene_id: str | None = None) -> Scene:
    if sum(x is not None for x in (p.asset_id, p.demo, p.library_ref)) != 1:
        raise Rejected("invalid_payload", "Укажите ровно одно: asset_id, demo или library_ref")
    if s.content_lock is not None and p.library_ref is None:
        # a library-bound campaign uses only its pinned set: no uploads, no demo maps behind its back
        raise Rejected("not_in_set", "В кампании набора — только карты набора")
    if p.library_ref:
        url, w, h, cell = _library_map(s, p.library_ref)
    elif p.asset_id:
        a = ctx.db.get(AssetRow, p.asset_id)
        if a is None:
            raise Rejected("unknown_asset", "Файл карты не найден")
        url, w, h, cell = f"/api/assets/{a.id}", a.width, a.height, p.map_cell_px or 70
    else:
        d = DEMO_MAPS.get(p.demo or "")
        if d is None:
            raise Rejected("unknown_demo", "Демо-карта не найдена")
        url, w, h, cell = d.url, d.w, d.h, d.cell
    sid = scene_id or new_id()[:12]
    sc = Scene(
        id=sid, name=p.name.strip(), asset_id=p.asset_id, map_url=url, map_w_px=w, map_h_px=h, library_ref=p.library_ref,
        grid=Grid(map_cell_px=cell),
        placement=MapPlacement(center_mm=Vec(x=s.projection.table_w_mm / 2, y=s.projection.table_h_mm / 2),
                               anchor_map_px=Vec(x=w / 2, y=h / 2)),
    )
    s.scenes[sid] = sc
    ctx.fog_commit(sc, fog.new_mask(w, h, revealed=False))  # "initially hide the map"
    if s.working_scene_id is None:
        s.working_scene_id = sid
    return sc


def scene_create(ctx: Ctx, s: SessionState, p: SceneCreate) -> None:
    ctx.data["scene_id"] = make_scene(ctx, s, p).id


class SceneRename(_P):
    scene_id: str
    name: str = Field(min_length=1, max_length=80)


def scene_rename(ctx: Ctx, s: SessionState, p: SceneRename) -> None:
    _scene(s, p.scene_id).name = p.name.strip()


def _scene_refs(s: SessionState, scene_id: str) -> bool:
    for e in s.events:
        if e.scene_id == scene_id or any(getattr(a, "scene_id", None) == scene_id for a in e.actions):
            return True
    return False


def _owned(s: SessionState) -> dict:
    """Maps of the running adventure by scene id: their scenes, regions, tokens and grid are
    referenced by the scenario and must not be deleted or rescaled (audit G1-05). Ordinary
    play (moving tokens, fog, publishing, renaming) stays free."""
    if s.adventure is None:
        return {}
    from app.adventure.scenario import ScenarioError, load_scenario  # no import cycle at load time
    try:
        return {m.id: m for m in load_scenario(s.adventure.scenario_id).maps}
    except ScenarioError:
        return {}


def _protect(s: SessionState, scene_id: str, what: str, key: str | None = None) -> None:
    m = _owned(s).get(scene_id)
    if m is None or (what == "region" and key not in m.regions) or (what == "token" and key not in m.tokens):
        return
    raise Rejected("scenario_owned", {
        "scene": "Эта сцена нужна приключению — её нельзя удалить",
        "grid": "Сетка этой сцены задана приключением — её нельзя менять",
        "region": "Эта область нужна приключению — её нельзя удалить",
        "token": "Этот маркер нужен приключению — его нельзя удалить (можно скрыть)",
    }[what])


def scene_delete(ctx: Ctx, s: SessionState, p: SceneRef) -> None:
    _scene(s, p.scene_id)
    _protect(s, p.scene_id, "scene")
    if s.published_scene_id == p.scene_id:
        raise Rejected("scene_published", "Нельзя удалить опубликованную сцену")
    if _scene_refs(s, p.scene_id):
        raise Rejected("scene_in_use", "Сцена используется в событиях сюжета")
    del s.scenes[p.scene_id]
    ctx.fog_drop_scene(p.scene_id)
    if s.working_scene_id == p.scene_id:
        s.working_scene_id = next(iter(s.scenes), None)


class SceneUpdate(_P):
    scene_id: str
    grid: Grid | None = None
    placement: MapPlacement | None = None


def scene_update(ctx: Ctx, s: SessionState, p: SceneUpdate) -> None:
    sc = _scene(s, p.scene_id)
    if p.grid is not None:
        if p.grid.map_cell_px != sc.grid.map_cell_px:
            _protect(s, p.scene_id, "grid")
        sc.grid = p.grid
    if p.placement is not None:
        sc.placement = p.placement


def scene_publish(ctx: Ctx, s: SessionState, p: SceneRef) -> None:
    _scene(s, p.scene_id)
    s.published_scene_id = p.scene_id  # blackout is NOT lifted implicitly


def scene_select(ctx: Ctx, s: SessionState, p: SceneRef) -> None:
    _scene(s, p.scene_id)
    s.working_scene_id = p.scene_id  # does not change what the display shows


# --- fog ---------------------------------------------------------------------------

Mode = Literal["reveal", "hide"]


class FogPaint(_P):
    scene_id: str
    mode: Mode
    radius_map_px: float = Field(gt=0, le=5000)
    points: list[Vec] = Field(min_length=1, max_length=400)


def fog_paint(ctx: Ctx, s: SessionState, p: FogPaint) -> None:
    sc = _scene(s, p.scene_id)
    ctx.fog_commit(sc, fog.paint(ctx.fog_png(sc), sc.map_w_px, sc.map_h_px, p.mode,
                                 [(v.x, v.y) for v in p.points], p.radius_map_px), opening=p.mode == "reveal")


class FogRect(_P):
    scene_id: str
    mode: Mode
    x_map_px: float = Field(ge=-1e6, le=1e6)
    y_map_px: float = Field(ge=-1e6, le=1e6)
    w_map_px: float = Field(gt=0, le=1e6)
    h_map_px: float = Field(gt=0, le=1e6)


def fog_rect(ctx: Ctx, s: SessionState, p: FogRect) -> None:
    sc = _scene(s, p.scene_id)
    ctx.fog_commit(sc, fog.rect(ctx.fog_png(sc), sc.map_w_px, sc.map_h_px, p.mode,
                                p.x_map_px, p.y_map_px, p.w_map_px, p.h_map_px), opening=p.mode == "reveal")


def _fog_region(ctx: Ctx, s: SessionState, scene_id: str, region_id: str, mode: Mode) -> None:
    sc = _scene(s, scene_id)
    r = sc.regions.get(region_id)
    if r is None:
        raise Rejected("unknown_region", "Область не найдена")
    ctx.fog_commit(sc, fog.rect(ctx.fog_png(sc), sc.map_w_px, sc.map_h_px, mode,
                                r.x_map_px, r.y_map_px, r.w_map_px, r.h_map_px), opening=mode == "reveal")


class FogRegion(_P):
    scene_id: str
    region_id: str
    mode: Mode


def fog_region(ctx: Ctx, s: SessionState, p: FogRegion) -> None:
    _fog_region(ctx, s, p.scene_id, p.region_id, p.mode)


class FogReset(_P):
    scene_id: str
    revealed: bool = False


def fog_reset(ctx: Ctx, s: SessionState, p: FogReset) -> None:
    sc = _scene(s, p.scene_id)
    ctx.fog_commit(sc, fog.new_mask(sc.map_w_px, sc.map_h_px, revealed=p.revealed), opening=p.revealed)


def fog_undo(ctx: Ctx, s: SessionState, p: SceneRef) -> None:
    ctx.fog_undo(_scene(s, p.scene_id))


class FogEnabled(_P):
    scene_id: str
    enabled: bool


def fog_set_enabled(ctx: Ctx, s: SessionState, p: FogEnabled) -> None:
    _scene(s, p.scene_id).fog.enabled = p.enabled


# --- tokens & regions -------------------------------------------------------------------

class TokenNew(_P):
    label: str = Field("", max_length=40)
    pos_map_px: Vec
    size_mm: float = Field(25, ge=5, le=300)
    color: str = Field("#d94a4a", pattern=r"^#[0-9a-fA-F]{6}$")
    hidden: bool = False
    entity_ref: str | None = Field(None, max_length=140)


class TokenCreate(_P):
    scene_id: str
    token: TokenNew


def token_create(ctx: Ctx, s: SessionState, p: TokenCreate) -> None:
    sc = _scene(s, p.scene_id)
    if len(sc.tokens) >= 500:
        raise Rejected("too_many_tokens", "Слишком много маркеров на сцене")
    ref = p.token.entity_ref
    if ref is not None and (s.content_lock is None or ref not in s.content_lock.allowed_entities):
        # only a set-bound campaign has entities, and only those of its pinned set (checked here,
        # on the server: a direct API call cannot mix in another world's entity)
        raise Rejected("not_in_set", "Этого объекта нет в наборе кампании")
    tid = new_id()[:12]
    sc.tokens[tid] = Token(id=tid, **p.token.model_dump())
    ctx.data["token_id"] = tid


class TokenPatch(_P):
    label: str | None = Field(None, max_length=40)
    pos_map_px: Vec | None = None
    size_mm: float | None = Field(None, ge=5, le=300)
    color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    hidden: bool | None = None


class TokenUpdate(_P):
    scene_id: str
    token_id: str
    patch: TokenPatch


def _token(sc: Scene, token_id: str) -> Token:
    t = sc.tokens.get(token_id)
    if t is None:
        raise Rejected("unknown_token", "Маркер не найден")
    return t


def token_update(ctx: Ctx, s: SessionState, p: TokenUpdate) -> None:
    sc = _scene(s, p.scene_id)
    t = _token(sc, p.token_id)
    sc.tokens[t.id] = Token.model_validate(t.model_dump() | p.patch.model_dump(exclude_none=True))


class TokenRef(_P):
    scene_id: str
    token_id: str


def token_delete(ctx: Ctx, s: SessionState, p: TokenRef) -> None:
    sc = _scene(s, p.scene_id)
    _token(sc, p.token_id)
    _protect(s, p.scene_id, "token", p.token_id)
    for e in s.events:
        if any(getattr(a, "token_id", None) == p.token_id for a in e.actions):
            raise Rejected("token_in_use", "Маркер используется в событиях сюжета")
    del sc.tokens[p.token_id]


class RegionNew(_P):
    name: str = Field(min_length=1, max_length=60)
    x_map_px: float = Field(ge=-1e6, le=1e6)
    y_map_px: float = Field(ge=-1e6, le=1e6)
    w_map_px: float = Field(gt=0, le=1e6)
    h_map_px: float = Field(gt=0, le=1e6)


class RegionCreate(_P):
    scene_id: str
    region: RegionNew


def region_create(ctx: Ctx, s: SessionState, p: RegionCreate) -> None:
    sc = _scene(s, p.scene_id)
    rid = new_id()[:12]
    sc.regions[rid] = Region(id=rid, **p.region.model_dump())
    ctx.data["region_id"] = rid


class RegionRef(_P):
    scene_id: str
    region_id: str


def region_delete(ctx: Ctx, s: SessionState, p: RegionRef) -> None:
    sc = _scene(s, p.scene_id)
    if p.region_id not in sc.regions:
        raise Rejected("unknown_region", "Область не найдена")
    _protect(s, p.scene_id, "region", p.region_id)
    for e in s.events:
        if any(getattr(a, "region_id", None) == p.region_id for a in e.actions):
            raise Rejected("region_in_use", "Область используется в событиях сюжета")
    del sc.regions[p.region_id]


# --- story & events ---------------------------------------------------------------------

class StoryConfigure(_P):
    beats: list[Beat] = Field(max_length=200)
    events: list[EventDef] = Field(max_length=500)


def _validate_story(s: SessionState, beats: list[Beat], events: list[EventDef]) -> None:
    bids = [b.id for b in beats]
    eids = [e.id for e in events]
    if len(set(bids)) != len(bids) or len(set(eids)) != len(eids):
        raise Rejected("duplicate_id", "Повторяющиеся идентификаторы этапов или событий")
    for b in beats:
        if any(n not in bids for n in b.next):
            raise Rejected("unknown_beat", f"Этап «{b.name}»: переход на несуществующий этап")
        if any(e not in eids for e in b.on_enter):
            raise Rejected("unknown_event", f"Этап «{b.name}»: неизвестное событие")
    for e in events:
        if e.scene_id is not None and e.scene_id not in s.scenes:
            raise Rejected("unknown_scene", f"Событие «{e.name}»: сцена не найдена")
        if any(b not in bids for b in e.beat_ids):
            raise Rejected("unknown_beat", f"Событие «{e.name}»: этап не найден")
        for a in e.actions:
            sc_id = getattr(a, "scene_id", None)
            if sc_id is not None and sc_id not in s.scenes:
                raise Rejected("unknown_scene", f"Событие «{e.name}»: сцена действия не найдена")
            if a.type in ("fog.reveal_region", "fog.hide_region") and a.region_id not in s.scenes[sc_id].regions:
                raise Rejected("unknown_region", f"Событие «{e.name}»: область не найдена")
            if a.type in ("token.show", "token.hide") and a.token_id not in s.scenes[sc_id].tokens:
                raise Rejected("unknown_token", f"Событие «{e.name}»: маркер не найден")


def story_configure(ctx: Ctx, s: SessionState, p: StoryConfigure) -> None:
    _validate_story(s, p.beats, p.events)
    s.story.beats = p.beats
    s.events = p.events
    ids = {b.id for b in p.beats}
    if s.story.current_beat_id not in ids:
        s.story.current_beat_id = None
    keep = {e.id for e in p.events}
    s.executed = {k: v for k, v in s.executed.items() if k in keep}


def apply_actions(ctx: Ctx, s: SessionState, actions: list) -> None:
    """Shared by story events and the adventure engine (ADR-0008)."""
    for a in actions:
        if a.type in ("fog.reveal_region", "fog.hide_region"):
            _fog_region(ctx, s, a.scene_id, a.region_id, "reveal" if a.type == "fog.reveal_region" else "hide")
        elif a.type in ("token.show", "token.hide"):
            _token(_scene(s, a.scene_id), a.token_id).hidden = a.type == "token.hide"
        elif a.type == "scene.publish":
            _scene(s, a.scene_id)
            s.published_scene_id = a.scene_id
        elif a.type == "blackout.on":
            s.blackout = True
        elif a.type == "flag.set":
            s.story.flags[a.name] = a.value


def execute_event(ctx: Ctx, s: SessionState, e: EventDef, cause: str) -> str:
    """Apply all actions of one event atomically (any failure rejects the whole command)."""
    apply_actions(ctx, s, e.actions)
    exec_id = new_id()
    ctx.db.add(EventExecutionRow(
        execution_id=exec_id, session_id=ctx.session_id, definition_id=e.id, triggering_command_id=ctx.command_id,
        initiator=ctx.principal.name, revision=s.revision + 1, status="committed", cause=cause, created_at=utcnow()))
    if e.one_shot:
        s.executed[e.id] = exec_id
    # A hidden (non-remote) event is GM-only on every channel, live messages included (audit А-02).
    ctx.live.append(Live(GM_REMOTE if e.remote else GM_ONLY,
                         {"type": "event_executed", "event_id": e.id, "name": e.name,
                          "execution_id": exec_id, "cause": cause}))
    return exec_id


class EventRef(_P):
    event_id: str


def event_trigger(ctx: Ctx, s: SessionState, p: EventRef) -> None:
    e = next((x for x in s.events if x.id == p.event_id), None)
    if e is None or (ctx.principal.role != "gm" and not e.remote):
        raise Rejected("unknown_event", "Событие не найдено")  # hidden events are indistinguishable from missing
    st = event_status(s, e)
    if st == "done":
        raise Rejected("already_executed", "Событие уже выполнено")
    if st == "unavailable":
        raise Rejected("not_available", "Событие недоступно на текущем этапе или сцене")
    ctx.data["execution_id"] = execute_event(ctx, s, e, "manual")


class StoryAdvance(_P):
    from_beat_id: str | None  # the stage the sender saw: a stale tap cannot skip a stage
    to_beat_id: str
    force: bool = False  # GM only: jump to any stage (still runs its on-enter events)


def story_advance(ctx: Ctx, s: SessionState, p: StoryAdvance) -> None:
    beats = {b.id: b for b in s.story.beats}
    if p.to_beat_id not in beats:
        raise Rejected("unknown_beat", "Этап не найден")
    if p.from_beat_id != s.story.current_beat_id:
        raise Rejected("wrong_stage", "Этап уже изменился — обновите экран")
    cur = beats.get(s.story.current_beat_id or "")
    allowed = (cur is None and ctx.principal.role == "gm") or (cur is not None and p.to_beat_id in cur.next)
    if p.force:
        if ctx.principal.role != "gm":
            raise Rejected("forbidden", "Только ведущий может перейти на произвольный этап")
        allowed = True
    if not allowed:
        raise Rejected("not_a_transition", "Такого перехода нет")
    s.story.current_beat_id = p.to_beat_id
    ran = []
    for eid in beats[p.to_beat_id].on_enter:
        e = next((x for x in s.events if x.id == eid), None)
        if e is None or (e.one_shot and e.id in s.executed):
            continue  # entering a stage again never repeats a one-shot consequence
        if e.scene_id is not None and e.scene_id != s.published_scene_id and not any(
                a.type == "scene.publish" and a.scene_id == e.scene_id for a in e.actions):
            continue
        exec_id = execute_event(ctx, s, e, f"story_beat.entered:{p.to_beat_id}")
        if ctx.principal.role == "gm" or e.remote:  # the caller learns only what it may see
            ran.append(exec_id)
    ctx.data["executions"] = ran


class EventReset(_P):
    scene_id: str | None = None  # None = all events


def event_reset(ctx: Ctx, s: SessionState, p: EventReset) -> None:
    ids = {e.id for e in s.events if p.scene_id is None or e.scene_id == p.scene_id}
    s.executed = {k: v for k, v in s.executed.items() if k not in ids}


# --- dice ------------------------------------------------------------------------------

def _publish_roll(ctx: Ctx, s: SessionState, r: RollResult) -> None:
    ctx.db.add(DiceRollRow(id=r.id, session_id=ctx.session_id, command_id=ctx.command_id, visibility=r.visibility,
                           result_json=r.model_dump_json(), created_at=r.created_at))
    ctx.data["roll"] = r.model_dump()
    audience = {"gm", "remote"}
    if r.visibility == "public":
        audience.add("player")  # the players' own screen (G1); blackout only darkens the table
        audience.add("hero")  # hero phones (follow-up E3) see public rolls like the players' screen
        if not s.blackout:  # blackout has priority: nothing on the table
            audience.add("display")
    ctx.live.append(Live(frozenset(audience), {"type": "dice", "roll": r.model_dump()}))


def dice_roll(ctx: Ctx, s: SessionState, p: RollRequest) -> None:
    values = roll_values(p, ctx.rng)
    _publish_roll(ctx, s, RollResult(
        id=new_id(), sides=p.sides, count=p.count, modifier=p.modifier, values=values,
        total=sum(values) + p.modifier, source="digital", visibility=p.visibility, label=p.label,
        initiator=ctx.principal.name, created_at=utcnow()))


def dice_record_manual(ctx: Ctx, s: SessionState, p: ManualRoll) -> None:
    _publish_roll(ctx, s, RollResult(
        id=new_id(), sides=p.sides, count=p.count, modifier=p.modifier, values=p.values,
        total=sum(p.values) + p.modifier, source="manual", visibility=p.visibility, label=p.label,
        initiator=ctx.principal.name, created_at=utcnow()))


def dice_settings(ctx: Ctx, s: SessionState, p: DiceSettings) -> None:
    s.dice = p


def _scene_ids(obj: Any) -> set[str]:
    """Every `scene_id` named anywhere in a payload (incl. story events and their actions)."""
    if isinstance(obj, dict):
        out = {v for k, v in obj.items() if k == "scene_id" and isinstance(v, str)}
        for v in obj.values():
            out |= _scene_ids(v)
        return out
    if isinstance(obj, list):
        return set().union(*(_scene_ids(v) for v in obj)) if obj else set()
    return set()


def blind_hidden_scenes(s: SessionState) -> set[str]:
    """Scenes a blind adventure has not reached yet: every scene but the one on the table. The GM
    view (domain.state.gm_view) already hides them; commands treat them as nonexistent too."""
    if s.content_lock is None or not s.content_lock.blind:
        return set()
    return set(s.scenes) - {s.published_scene_id}


def _blind_safe(fn: Handler) -> Handler:
    """Follow-up T1 (EV-01): a direct GM command cannot publish, select, edit or fog a scene still
    ahead of a blind adventure. The answer is the same as for an unknown id (no hint the id is
    real). Engine transitions use apply_actions directly and are not affected."""
    @functools.wraps(fn)
    def guarded(ctx: Ctx, s: SessionState, p: BaseModel) -> None:
        hidden = blind_hidden_scenes(s)
        if hidden and _scene_ids(p.model_dump(mode="json")) & hidden:
            raise Rejected("unknown_scene", "Сцена не найдена")
        fn(ctx, s, p)
    return guarded


HANDLERS: dict[str, Spec] = {
    "campaign.rename": Spec(Name, campaign_rename),
    "projection.set": Spec(ProjectionProfile, projection_set),
    "projection.mark_verified": Spec(Verified, projection_mark_verified),
    "projection.save_profile": Spec(Name, projection_save_profile),
    "projection.load_profile": Spec(ProfileRef, projection_load_profile),
    "blackout.set": Spec(Flag, blackout_set, GM_REMOTE),
    "test_pattern.set": Spec(Flag, test_pattern_set),
    "scene.create": Spec(SceneCreate, scene_create),
    "scene.rename": Spec(SceneRename, scene_rename),
    "scene.delete": Spec(SceneRef, scene_delete),
    "scene.update": Spec(SceneUpdate, scene_update),
    "scene.publish": Spec(SceneRef, scene_publish),
    "scene.select_working": Spec(SceneRef, scene_select),
    "fog.paint": Spec(FogPaint, fog_paint),
    "fog.rect": Spec(FogRect, fog_rect),
    "fog.region": Spec(FogRegion, fog_region),
    "fog.reset": Spec(FogReset, fog_reset),
    "fog.undo": Spec(SceneRef, fog_undo),
    "fog.set_enabled": Spec(FogEnabled, fog_set_enabled),
    "token.create": Spec(TokenCreate, token_create),
    "token.update": Spec(TokenUpdate, token_update),
    "token.delete": Spec(TokenRef, token_delete),
    "region.create": Spec(RegionCreate, region_create),
    "region.delete": Spec(RegionRef, region_delete),
    "story.configure": Spec(StoryConfigure, story_configure),
    "story.advance": Spec(StoryAdvance, story_advance, GM_REMOTE),
    "event.trigger": Spec(EventRef, event_trigger, GM_REMOTE),
    "event.reset": Spec(EventReset, event_reset),
    "dice.roll": Spec(RollRequest, dice_roll, GM_REMOTE),
    "dice.record_manual": Spec(ManualRoll, dice_record_manual, GM_REMOTE),
    "dice.settings": Spec(DiceSettings, dice_settings),
}

# Every M1 command goes through the blind guard (a no-op for ordinary campaigns).
HANDLERS = {k: replace(v, fn=_blind_safe(v.fn)) for k, v in HANDLERS.items()}
