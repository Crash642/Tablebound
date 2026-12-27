"""Rules-v2 HTTP API, mounted at /api/v2 (ADR-0012).

Principals come from the app's own resolver (main.py): a loopback client is the GM / trusted local author;
a LAN request carries a paired device token and gets that device's role. Workshop, library, import/export,
saves, legacy actions and playthrough lifecycle are GM-on-this-computer only (never over LAN). Playthrough
state is role-filtered by store.playthroughs.audience_for + app.game.views: the GM view only to the GM on this
computer in a GM-mode playthrough (or the author of an editor test); a no-GM host sees the table, a solo PC its
heroes, a paired device only the heroes it controls. Without app.game.views the answer is 501, never raw state.
Errors: {"error": {"code", "message", "params"}} like the rest of the API.
"""

from __future__ import annotations

import functools
import json
from typing import Any, Callable

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app.game import issue_texts
from app.services.lan import is_lan
from app.store import db as store_db
from app.store import legacy
from app.store.campaigns import Campaigns
from app.store.db import Store
from app.store.errors import Invalid, StoreError
from app.store.library import Library
from app.store.maps import Maps
from app.store.playthroughs import Actor, PlayCommand, Playthroughs, StaleRevision, audience_for
from app.store.transfer import MAX_PACKAGE_BYTES, Exporter, Importer


# ---------------------------------------------------------------- bodies

class DefIn(BaseModel):
    definition: dict


class DefUpdate(BaseModel):
    definition: dict
    expected_version: int = Field(ge=1)   # required: an update without the known version is a lost update


class RenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    expected_version: int | None = Field(default=None, ge=1)


class CloneIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    id: str | None = Field(default=None, max_length=96)


class BatchIn(BaseModel):
    definitions: list[dict] = Field(max_length=5000)
    dry_run: bool = False


class SuggestIn(BaseModel):
    kind: str
    subtype: str | None = None
    role: str | None = None
    property: str | None = None
    base: str | None = Field(default=None, max_length=80)


class MapIn(BaseModel):
    map: dict


class MapUpdate(BaseModel):
    map: dict
    expected_version: int = Field(ge=1)   # required: an update without the known version is a lost update


class CampaignIn(BaseModel):
    campaign: dict


class FillRequestIn(BaseModel):
    group: str = Field(min_length=1, max_length=120)
    count: int = Field(default=1, ge=1, le=50)
    region: str | None = Field(default=None, max_length=64)


class MapFillIn(BaseModel):
    map: dict
    seed: int = Field(default=1, ge=0, le=2**31 - 1)
    requests: list[FillRequestIn] = Field(default_factory=list, max_length=20)
    clear_only: bool = False
    allow_partial: bool = False           # explicit «place what fits»: a partial layout instead of a refusal
    keep_generated: bool = False          # «add more»: earlier generated objects stay, new ones are added


class SceneFillIn(BaseModel):
    campaign: dict | None = None          # the editor's unsaved draft; None = the stored draft
    seed: int = Field(default=1, ge=0, le=2**31 - 1)
    requests: list[FillRequestIn] = Field(default_factory=list, max_length=20)
    clear_only: bool = False
    allow_partial: bool = False
    keep_generated: bool = False


class CampaignUpdate(BaseModel):
    campaign: dict
    expected_rev: int = Field(ge=1)       # required: an update without the known revision is a lost update


class PlaythroughIn(BaseModel):
    campaign_id: str = Field(max_length=96)
    version: int = Field(ge=1)
    mode: str = Field(max_length=16)
    test: bool = False
    setup: dict = Field(default_factory=dict)


class SaveIn(BaseModel):
    expected_revision: int | None = Field(default=None, ge=0)


class ResumeIn(BaseModel):
    discard_unsaved: bool = False


class ArchiveIn(BaseModel):
    name: str = Field(max_length=40)
    confirm: bool = False


def _err(status: int, code: str, message: str, **params: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "params": params}})


def build_router(store: Store, principal: Callable[[Request], Any], *,
                 playthroughs: Playthroughs | None = None,
                 lobby_exists: Callable[[str], bool] | None = None) -> APIRouter:
    """principal(request) -> object with .role/.device_id, or None (unpaired LAN client).

    playthroughs: the app passes the play layer's store (app.api.play PlayService.plays) so this route applies
    the same command policy (seat-owner-only physical roll, device roles); lobby_exists(pid) True means the
    playthrough is started only through the lobby (POST /api/v2/play/{pid}/start), never through this route."""
    router = APIRouter(prefix="/api/v2")
    lib = Library(store)
    maps = Maps(store)
    camps = Campaigns(store, lib, maps)
    plays = playthroughs or Playthroughs(store)
    exporter, importer = Exporter(store), Importer(store)

    def guarded(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            try:
                return fn(*a, **kw)
            except StaleRevision as e:
                r = e.body()
                r["error"]["params"]["state"] = e.view
                return JSONResponse(status_code=409, content=r)
            except StoreError as e:
                return JSONResponse(status_code=e.status, content=e.body())
        return wrapper

    # ------------------------------------------------------------ principals
    def who(request: Request):
        p = principal(request)
        if p is None:
            raise _Denied(401, "unauthorized", "Требуется сопряжение устройства")
        return p

    def author(request: Request):
        """GM / trusted local author on this computer: never over LAN."""
        if is_lan(request.scope):
            raise _Denied(403, "lan_forbidden", "Недоступно по локальной сети")
        p = who(request)
        if p.role != "gm":
            raise _Denied(403, "forbidden", "Недостаточно прав")
        return p

    def actor_of(request: Request) -> tuple[Actor, bool]:
        p = who(request)
        return Actor(p.role, getattr(p, "device_id", None)), is_lan(request.scope)

    def view(info: dict, state: dict, actor: Actor, lan: bool) -> dict:
        return plays.view(info, state, actor, lan)

    def gm_state(info: dict, state: dict) -> dict:
        """After create/resume (already committed): the GM view of the state."""
        return {"state": view(info, state, Actor("gm"), False)}

    def denied(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            try:
                return fn(*a, **kw)
            except _Denied as d:
                return _err(d.status, d.code, d.message)
        return wrapper

    def ep(method: str, path: str, **kw):
        deco = getattr(router, method)(path, **kw)
        return lambda fn: deco(denied(guarded(fn)))

    # ------------------------------------------------------------ store / legacy
    @ep("get", "/store")
    def store_status(request: Request):
        author(request)
        return {"format": store_db.FORMAT, "schema": store_db.SCHEMA, "file": store_db.DB_NAME,
                "created_at": store.meta("created_at"), "seed": store.seed_report or None,
                "legacy": legacy.status(store.data_dir)}

    @ep("post", "/store/backup")
    def store_backup(request: Request):
        author(request)
        return {"backup": store_db.backup(store, "manual").name}

    @ep("get", "/legacy")
    def legacy_status(request: Request):
        author(request)
        return legacy.status(store.data_dir)

    @ep("post", "/legacy/archive")
    def legacy_archive(body: ArchiveIn, request: Request):
        author(request)
        return legacy.archive(store.data_dir, body.name, confirm=body.confirm)

    # ------------------------------------------------------------ library
    @ep("get", "/library/definitions")
    def defs_search(request: Request, kind: str | None = None, subtype: str | None = None, status: str | None = None,
                    tag: list[str] | None = Query(None), set_: list[str] | None = Query(None, alias="set"),
                    setting: str | None = None,
                    q: str | None = None, origin: str | None = None, limit: int = 200, offset: int = 0,
                    sort: str = "name"):
        author(request)
        return lib.search(kind=kind, subtype=subtype, status=status, tags=tag or (), sets=set_ or (), setting=setting,
                          q=q, origin=origin, limit=limit, offset=offset, sort=sort)

    @ep("get", "/library/tree")
    def defs_tree(request: Request):
        """D12: kind → subtype counts of the whole catalogue for the Workshop tree."""
        author(request)
        return lib.tree()

    @ep("post", "/library/definitions", status_code=201)
    def defs_create(body: DefIn, request: Request):
        author(request)
        return lib.create(body.definition)

    @ep("post", "/library/import")
    def defs_batch(body: BatchIn, request: Request):
        author(request)
        return lib.batch_import(body.definitions, dry_run=body.dry_run)

    @ep("post", "/library/suggest-name")
    def defs_suggest(body: SuggestIn, request: Request):
        author(request)
        name = lib.suggest_name(body.kind, body.subtype, body.role, body.property, body.base)
        return {"name": name, "free": name is not None}

    @ep("post", "/library/seed-core")
    def defs_seed(request: Request):
        author(request)
        return lib.seed_core()

    @ep("get", "/library/definitions/{def_id}")
    def defs_get(def_id: str, request: Request, version: int | None = None):
        author(request)
        return lib.get(def_id, version)

    @ep("get", "/library/definitions/{def_id}/versions")
    def defs_versions(def_id: str, request: Request):
        author(request)
        return lib.versions(def_id)

    @ep("put", "/library/definitions/{def_id}")
    def defs_update(def_id: str, body: DefUpdate, request: Request):
        author(request)
        return lib.update(def_id, body.definition, body.expected_version)

    @ep("post", "/library/definitions/{def_id}/rename")
    def defs_rename(def_id: str, body: RenameIn, request: Request):
        author(request)
        return lib.rename(def_id, body.name, body.expected_version)

    @ep("post", "/library/definitions/{def_id}/clone", status_code=201)
    def defs_clone(def_id: str, body: CloneIn, request: Request):
        author(request)
        return lib.clone(def_id, body.name, body.id)

    @ep("get", "/library/definitions/{def_id}/where-used")
    def defs_where(def_id: str, request: Request):
        author(request)
        lib.get(def_id)
        return lib.where_used(def_id)

    @ep("delete", "/library/definitions/{def_id}")
    def defs_delete(def_id: str, request: Request):
        author(request)
        lib.delete(def_id)
        return {"deleted": def_id}

    # ------------------------------------------------------------ maps
    @ep("get", "/maps")
    def maps_list(request: Request, q: str | None = None):
        author(request)
        return maps.list(q)

    @ep("post", "/maps", status_code=201)
    def maps_create(body: MapIn, request: Request):
        author(request)
        return maps.create(body.map)

    @ep("post", "/maps/fill")
    def maps_fill(body: MapFillIn, request: Request):
        """Random filling of the editor's unsaved map (nothing is stored)."""
        from app.game.map_fill import MapFillRequest, clear_unpinned, fill_map
        from app.game.world import MapDef
        author(request)
        try:
            m = MapDef.model_validate(body.map)
        except ValueError as e:
            raise Invalid("invalid_map", "Карта заполнена неверно", detail=str(e)[:300]) from None
        if body.clear_only:
            return {"ok": True, "map": json.loads(clear_unpinned(m).model_dump_json()), "placed": [], "problems": [],
                    "requested": 0, "placeable": 0, "reroll_seed": None}
        res = fill_map(m, lib.catalog(), [MapFillRequest(r.group, r.count, r.region) for r in body.requests],
                       seed=body.seed, allow_partial=body.allow_partial, keep_generated=body.keep_generated)
        # a refusal returns the map exactly as it was sent: the draft keeps everything it had
        out_map = body.map if res.map is m else json.loads(res.map.model_dump_json())
        return {"ok": res.ok, "map": out_map, "placed": res.placed, "problems": res.problems,
                "requested": res.requested, "placeable": res.placeable, "reroll_seed": res.reroll_seed}

    @ep("get", "/maps/{map_id}")
    def maps_get(map_id: str, request: Request, version: int | None = None):
        author(request)
        return maps.get(map_id, version)

    @ep("get", "/maps/{map_id}/versions")
    def maps_versions(map_id: str, request: Request):
        author(request)
        return maps.versions(map_id)

    @ep("put", "/maps/{map_id}")
    def maps_update(map_id: str, body: MapUpdate, request: Request):
        author(request)
        return maps.update(map_id, body.map, body.expected_version)

    @ep("post", "/maps/{map_id}/rename")
    def maps_rename(map_id: str, body: RenameIn, request: Request):
        author(request)
        return maps.rename(map_id, body.name, body.expected_version)

    @ep("get", "/maps/{map_id}/where-used")
    def maps_where(map_id: str, request: Request):
        author(request)
        maps.get(map_id)
        return maps.where_used(map_id)

    @ep("delete", "/maps/{map_id}")
    def maps_delete(map_id: str, request: Request):
        author(request)
        maps.delete(map_id)
        return {"deleted": map_id}

    @ep("get", "/maps/{map_id}/export")
    def maps_export(map_id: str, request: Request, version: int | None = None):
        author(request)
        data, warnings = exporter.export_map(map_id, version)
        return _zip_response(data, f"{map_id}.map.zip", warnings)

    @ep("get", "/maps/{map_id}/export/preview")
    def maps_export_preview(map_id: str, request: Request, version: int | None = None):
        author(request)
        return exporter.preview_map(map_id, version)

    # ------------------------------------------------------------ campaigns
    @ep("get", "/campaigns")
    def camps_list(request: Request):
        author(request)
        return camps.list()

    @ep("post", "/campaigns", status_code=201)
    def camps_create(body: CampaignIn, request: Request):
        author(request)
        return camps.create(body.campaign)

    @ep("get", "/campaigns/{cid}")
    def camps_get(cid: str, request: Request):
        author(request)
        return camps.get(cid)

    @ep("put", "/campaigns/{cid}")
    def camps_update(cid: str, body: CampaignUpdate, request: Request):
        author(request)
        return camps.update(cid, body.campaign, body.expected_rev)

    @ep("delete", "/campaigns/{cid}")
    def camps_delete(cid: str, request: Request):
        author(request)
        camps.delete(cid)
        return {"deleted": cid}

    @ep("post", "/campaigns/{cid}/scenes/{sid}/fill")
    def camps_fill_scene(cid: str, sid: str, body: SceneFillIn, request: Request):
        author(request)
        out = camps.fill_scene(cid, sid, body.campaign, seed=body.seed,
                               requests=[r.model_dump() for r in body.requests], clear_only=body.clear_only,
                               allow_partial=body.allow_partial, keep_generated=body.keep_generated)
        # Russian texts by code, as the validation gives them (app.game.issue_texts)
        lang = "ru" if issue_texts.wants_ru(request.headers.get("accept-language")) else "en"
        out["issues"] = [issue_texts.localize(i, lang) for i in out["issues"]]
        return out

    @ep("post", "/campaigns/{cid}/validate")
    def camps_validate(cid: str, request: Request):
        author(request)
        out = camps.validate(cid)
        # Russian texts by code, as the library check and the publish refusal give them (app.game.issue_texts)
        lang = "ru" if issue_texts.wants_ru(request.headers.get("accept-language")) else "en"
        out["issues"] = [issue_texts.localize(i, lang) for i in out["issues"]]
        return out

    @ep("post", "/campaigns/{cid}/publish", status_code=201)
    def camps_publish(cid: str, request: Request):
        author(request)
        return camps.publish(cid)

    @ep("get", "/campaigns/{cid}/versions")
    def camps_versions(cid: str, request: Request):
        author(request)
        camps.get(cid)
        return camps.versions(cid)

    @ep("get", "/campaigns/{cid}/export")
    def camps_export(cid: str, request: Request):
        author(request)
        data, warnings = exporter.export_campaign(cid)
        return _zip_response(data, f"{cid}.campaign.zip", warnings)

    @ep("get", "/campaigns/{cid}/export/preview")
    def camps_export_preview(cid: str, request: Request):
        author(request)
        return exporter.preview_campaign(cid)

    @ep("post", "/import")
    def package_import(request: Request, file: UploadFile = File(...), resolutions: str = Form("{}"),
                       dry_run: bool = Form(False)):
        author(request)
        f = file.file
        f.seek(0, 2)
        if f.tell() > MAX_PACKAGE_BYTES:
            raise Invalid("package_too_large", "Пакет слишком большой")
        f.seek(0)
        try:
            res = json.loads(resolutions or "{}")
        except ValueError:
            raise Invalid("bad_resolutions", "resolutions должен быть JSON-объектом") from None
        if not isinstance(res, dict):
            raise Invalid("bad_resolutions", "resolutions должен быть JSON-объектом")
        return importer.import_package(f, resolutions=res, dry_run=dry_run)

    # ------------------------------------------------------------ launch menu (public cards only)
    @ep("get", "/catalog")
    def launch_catalog(request: Request):
        author(request)
        return camps.launch_catalog()

    # ------------------------------------------------------------ playthroughs
    @ep("post", "/playthroughs", status_code=201)
    def play_create(body: PlaythroughIn, request: Request):
        author(request)
        res = plays.create(body.campaign_id, body.version, body.mode, test=body.test, setup=body.setup)
        info = {k: v for k, v in res.items() if k != "state"}
        return info | gm_state(info, res["state"])

    @ep("get", "/playthroughs")
    def play_list(request: Request, include_test: bool = False):
        author(request)
        return plays.list(include_test)

    @ep("get", "/playthroughs/{pid}/state")
    def play_state(pid: str, request: Request):
        actor, lan = actor_of(request)
        info, state = plays.load(pid)
        if info["test"] and (lan or actor.role != "gm"):
            raise _Denied(403, "forbidden", "Тестовое прохождение доступно только в Мастерской")
        return info | {"state": view(info, state, actor, lan)}

    @ep("post", "/playthroughs/{pid}/commands")
    def play_command(pid: str, cmd: PlayCommand, request: Request):
        actor, lan = actor_of(request)
        info, _ = plays.load(pid)
        if info["test"] and (lan or actor.role != "gm"):
            raise _Denied(403, "forbidden", "Тестовое прохождение доступно только в Мастерской")
        if cmd.type == "start" and not info["test"] and lobby_exists is not None and lobby_exists(pid):
            raise _Denied(409, "use_lobby_start", "Игра запускается из лобби (POST /api/v2/play/{pid}/start)")
        try:
            res = plays.apply(pid, cmd, actor)
        except StaleRevision as e:
            e.view = view(info, e.state, actor, lan)
            raise
        if res.get("log"):
            _, state = plays.load(pid)
            res = dict(res, log=plays.read_log(res["log"], state, plays.version_of(pid), live=not res.get("replayed"),
                                               aud=audience_for(actor, lan, info["mode"], info["test"], state)))
        return res

    @ep("post", "/playthroughs/{pid}/save-and-finish")
    def play_save(pid: str, body: SaveIn, request: Request):
        author(request)
        try:
            return plays.save_and_finish(pid, body.expected_revision)
        except StaleRevision as e:
            e.view = gm_state(plays.load(pid)[0], e.state)["state"]
            raise

    @ep("post", "/playthroughs/{pid}/resume")
    def play_resume(pid: str, body: ResumeIn, request: Request):
        author(request)
        res = plays.resume(pid, discard_unsaved=body.discard_unsaved)
        info = {k: v for k, v in res.items() if k != "state"}
        return info | gm_state(info, res["state"])

    @ep("delete", "/playthroughs/{pid}")
    def play_discard_test(pid: str, request: Request):
        author(request)
        plays.discard_test(pid)
        return {"deleted": pid}

    @ep("get", "/saves")
    def saves_list(request: Request):
        author(request)
        return plays.list_saves()

    return router


class _Denied(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _zip_response(data: bytes, filename: str, warnings: list[dict]) -> Response:
    return Response(content=data, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Export-Warnings": json.dumps([{k: w.get(k) for k in ("code", "asset_id", "map")} for w in warnings][:50],
                                        ensure_ascii=True)})
