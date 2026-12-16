"""FastAPI entry point: `uvicorn app.main:create_app --factory` (see scripts/run.ps1).

No app is created at import time, so importing this module (e.g. in tests) never touches data/.

Roles (ADR-0003, ADR-0005):
  main listener (127.0.0.1)  loopback client -> GM; WS role=display -> public view only
  LAN listener (explicit)    only paired devices with a token -> role of the device (remote)
  WS role=player (loopback only, like gm) -> player view: public table + adventure node (ADR-0008)
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, select

from app import config
from app.demo import build_demo
from app.domain import fog
from app.domain.dice import Rng, system_rng
from app.domain.state import SessionState, public_view, remote_view, snapshot_json
from app.realtime.hub import Conn, Hub, view_for
from app.library import importer as lib_import
from app.library import registry as lib_registry
from app.services import assets as asset_svc
from app.services import campaigns as campaign_svc
from app.services import hardware as hw_svc
from app.services import saves as save_svc
from app.services import settings as settings_svc
from app.services.auth import AuthService
from app.services.commands import (
    GM, CommandIn, CommandService, Principal, RevisionConflict, SessionNotFound, dumps, new_id,
)
from app.services.handlers import HANDLERS

log = logging.getLogger("tablebound")
from app.adventure.handlers import ADVENTURE_HANDLERS, list_saves
from app.adventure.scenario import ScenarioError, load_scenario, scenario_titles, set_user_loader
from app.content import authoring
from app.adventure.views import player_view
from app.services.guard import LOOPBACK_HOSTS, LocalGuard
from app.services.lan import LanServer, is_lan, qr_svg
from app.storage.db import (
    AppSetting, AssetRow, DiceRollRow, EventExecutionRow, FogMaskRow, ProjectionProfileRow, SessionRow,
    make_sessionmaker,
)

ASSET_ID = re.compile(r"^[0-9a-f]{64}$")


def _is_loopback(host: str | None) -> bool:
    try:
        return host is not None and ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "testclient"  # Starlette TestClient


class CampaignCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    template: Literal["empty", "demo", "adventure"] = "empty"
    scenario: str = Field("black_tower", pattern=r"^[A-Za-z0-9_\-]{1,64}$")  # template=adventure only
    mode: Literal["turns", "free"] = "turns"
    # The user's explicit permission to show the table in the new game (template=adventure).
    # Without it the new campaign stays dark, like every fresh campaign.
    show_table: bool = False
    # Follow-up E4 (template=adventure): an explicit rules profile and whether a GM runs the game.
    rules: str | None = Field(None, pattern=r"^[a-z_]{1,32}@[0-9]{1,3}$")
    with_gm: bool = False


class DocIn(BaseModel):
    """Authoring documents (table set / scenario draft): validated by app.content, not here."""
    doc: dict


class GenPreview(BaseModel):
    request: dict
    seeds: list[int] = Field(min_length=1, max_length=20)


class Reveal(BaseModel):
    confirm: bool


class SetStart(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    version: int = Field(ge=1)


class CampaignCopy(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=80)


class CampaignProfile(BaseModel):
    profile_id: str | None = Field(None, pattern=r"^[A-Za-z0-9_\-]{1,64}$")  # None = no own profile


def _err(status: int, code: str, message: str, **params) -> JSONResponse:
    """Errors carry a code (+ params) the client translates; message is the Russian fallback (G0.1)."""
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "params": params}})


class HeroInvite(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    hero_id: str = Field(min_length=1, max_length=64)
    host: bool = False


class HostFlag(BaseModel):
    on: bool


HERO_COMMANDS = frozenset({"adv.choose", "adv.use", "adv.give", "adv.recover", "adv.save", "adv.load",
                           "session.pause", "adv.roll_submit", "adv.roll_digital", "adv.roll_cancel",
                           "adv.request"})


class LanToggle(BaseModel):
    enabled: bool


class PairIn(BaseModel):
    code: str = Field(min_length=8, max_length=100)
    name: str = Field("Телефон", max_length=60)


def create_app(data_dir: Path | None = None, rng: Rng | None = None,
               lan_host: str | None = None, lan_port: int | None = None,
               allowed_hosts: frozenset[str] = LOOPBACK_HOSTS) -> FastAPI:
    data_dir = Path(data_dir or config.DATA_DIR)
    sm = make_sessionmaker(data_dir)
    hw = hw_svc.Hardware()
    library = lib_registry.Library(sm, data_dir)
    lib_registry.set_current(library)
    lib_import.recover(library)  # interrupted pack imports are rolled back before anything reads the index
    set_user_loader(authoring.user_loader(library))  # published user scenarios (u_...) for adv.start
    service = CommandService(sm, HANDLERS | ADVENTURE_HANDLERS | save_svc.SAVE_HANDLERS, rng or system_rng(), hw)
    auth = AuthService(sm)
    hub = Hub()
    lock = asyncio.Lock()
    assets_dir = data_dir / "assets"

    # --- campaigns --------------------------------------------------------------
    def run_setup(sid: str, type_: str, payload: dict) -> dict:
        res, _, _, _ = service.apply(sid, CommandIn(command_id=new_id(), type=type_, payload=payload),
                                     Principal("gm", "setup"))
        if res.status != "committed":
            raise RuntimeError(f"setup command {type_} rejected: {res.error}")
        return res.data or {}

    def create_campaign(name: str, template: str, scenario: str = "black_tower", mode: str = "turns",
                        show_table: bool = False, lock=None, first_map: str | None = None,
                        rules: str | None = None, with_gm: bool = False) -> str:
        if template == "adventure":  # validate first: a bad scenario must not leave an empty campaign (G1-01)
            try:
                load_scenario(scenario)
            except ScenarioError as e:
                raise HTTPException(422, f"Сценарий недоступен: {e}") from None
            if rules is not None:  # E4: refuse an unknown profile / a GM profile without a GM up front
                from app.adventure.rules import PROFILES
                prof = PROFILES.get(rules)
                if prof is None:
                    raise HTTPException(422, {"code": "unknown_rules", "message": "Такого профиля правил нет"})
                if prof.requires_gm and not with_gm:
                    raise HTTPException(422, {"code": "needs_gm",
                                              "message": "Этот профиль правил требует мастера, а игра создана без него"})
        sid = new_id()[:12]
        state = SessionState(name=name.strip(), content_lock=lock)  # lock: a set-bound campaign (N3)
        with sm() as db:
            db.add(SessionRow(id=sid, revision=0, state_json=snapshot_json(state)))
            campaign_svc.create_meta(db, sid, "adventure" if template == "adventure" else "table",
                                     scenario if template == "adventure" else None)
            db.commit()
        try:
            if template == "demo":
                build_demo(lambda t, p: run_setup(sid, t, p))
            elif first_map is not None:
                run_setup(sid, "scene.create", {"name": "Карта", "library_ref": first_map})
            elif template == "adventure":
                start = {"scenario": scenario, "mode": mode}
                if rules is not None or with_gm:  # E4: only an explicit choice adds a profile
                    start.update(rules=rules, with_gm=with_gm)
                run_setup(sid, "adv.start", start)
                # Lifted only with the user's explicit permission to show the table (audit G1-02):
                # a blackout the user has on stays on in the new game unless they said otherwise.
                if show_table:
                    run_setup(sid, "blackout.set", {"on": False})
        except Exception:
            with sm() as db:  # no half-built ghost campaign (G1-01)
                campaign_svc.remove(db, sid)
                db.commit()
            raise
        return sid

    def get_setting(key: str) -> str | None:
        with sm() as db:
            row = db.get(AppSetting, key)
            return row.value if row else None

    def set_setting(key: str, value: str) -> None:
        with sm() as db:
            row = db.get(AppSetting, key)
            if row is None:
                db.add(AppSetting(key=key, value=value))
            else:
                row.value = value
            db.commit()

    def active_session() -> str:
        sid = get_setting("active_session")
        with sm() as db:
            if sid and db.get(SessionRow, sid):
                return sid
            first = db.scalar(select(SessionRow.id).order_by(SessionRow.id))
        sid = first or create_campaign("Демо: склеп и руины", "demo")
        set_setting("active_session", sid)
        start_campaign(sid)
        return sid

    def start_campaign(sid: str) -> None:
        """A campaign becomes the one being played: its hardware profile by the priority chain
        (campaign -> global default -> built-in; G0.3) and its 'last played' time (G0.4)."""
        with sm() as db:
            hw.resolve(db, sid)
            campaign_svc.touch(db, sid)
            db.commit()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        start_campaign(active_session())  # first run: create the demo campaign
        yield
        await lan.stop()
        sm.kw["bind"].dispose()  # close SQLite connections: the WAL is checkpointed on exit

    app = FastAPI(title="Tablebound", version="0.1.0", lifespan=lifespan)
    app.add_middleware(LocalGuard, allowed_hosts=allowed_hosts)  # DNS rebinding + cross-site requests
    lan = LanServer(app, host=lan_host or os.environ.get("TABLETOP_LAN_HOST", "0.0.0.0"),
                    port=lan_port or int(os.environ.get("TABLETOP_LAN_PORT", "8001")))
    app.state.service, app.state.hub, app.state.auth, app.state.lan = service, hub, auth, lan
    app.state.library = library

    # --- principals ---------------------------------------------------------------
    def principal_http(request: Request) -> Principal | None:
        if is_lan(request.scope):
            h = request.headers.get("authorization", "")
            return auth.resolve(h[7:].strip() if h.lower().startswith("bearer ") else None)
        return GM if _is_loopback(request.client.host if request.client else None) else None

    def need(request: Request, *roles: str) -> Principal:
        p = principal_http(request)
        if p is None:
            raise HTTPException(401, "Требуется сопряжение устройства")
        if p.role not in roles:
            raise HTTPException(403, "Недостаточно прав")
        return p

    def need_main(request: Request) -> None:
        if is_lan(request.scope):
            raise HTTPException(403, "Недоступно по локальной сети")

    def load(sid: str) -> SessionState:
        try:
            return service.load(sid)
        except SessionNotFound:
            raise HTTPException(404, "Кампания не найдена") from None

    # --- basic ---------------------------------------------------------------------
    @app.get("/api/health")
    def health():
        return {"status": "ok", "protocol": config.PROTOCOL_VERSION}

    @app.get("/api/active")
    def active(request: Request):
        need_main(request)
        return {"session_id": active_session()}

    @app.get("/api/campaigns")
    def campaigns(request: Request):
        need(request, "gm")
        with sm() as db:
            out = campaign_svc.describe(db)
        return {"active": active_session(), "campaigns": sorted(out, key=lambda c: c["name"])}

    @app.post("/api/campaigns")
    async def campaign_create(body: CampaignCreate, request: Request):
        need(request, "gm")
        async with lock:
            sid = await asyncio.to_thread(create_campaign, body.name, body.template, body.scenario, body.mode,
                                          body.show_table, rules=body.rules, with_gm=body.with_gm)
        return {"id": sid}

    @app.post("/api/campaigns/{sid}/activate")
    async def campaign_activate(sid: str, request: Request):
        need(request, "gm")
        load(sid)
        async with lock:
            set_setting("active_session", sid)
            await asyncio.to_thread(start_campaign, sid)
            hub.broadcast_all({"type": "active_changed", "session_id": sid})
        return {"active": sid}

    @app.post("/api/campaigns/{sid}/copy")
    async def campaign_copy(sid: str, body: CampaignCopy, request: Request):
        need(request, "gm")
        need_main(request)
        st = load(sid)
        name = (body.name or f"{st.name} (копия)")[:80].strip()
        async with lock:
            def run() -> str:
                with sm() as db:
                    new = campaign_svc.copy(db, sid, name)
                    db.commit()
                    return new
            new = await asyncio.to_thread(run)
        return {"id": new}

    @app.delete("/api/campaigns/{sid}")
    async def campaign_delete(sid: str, request: Request):
        """Deletes the campaign with its saves and history; profiles and settings stay (G0-07).
        Deleting the active campaign makes another one active (or the demo, if none is left)."""
        need(request, "gm")
        need_main(request)
        load(sid)
        async with lock:
            def run() -> None:
                with sm() as db:
                    campaign_svc.remove(db, sid)
                    db.commit()
            await asyncio.to_thread(run)
            if get_setting("active_session") == sid:
                new = await asyncio.to_thread(active_session)
                hub.broadcast_all({"type": "active_changed", "session_id": new})
        return {"deleted": sid, "active": get_setting("active_session")}

    @app.put("/api/campaigns/{sid}/profile")
    async def campaign_profile(sid: str, body: CampaignProfile, request: Request):
        """Link the campaign to a hardware profile (a reference, never a copy)."""
        need(request, "gm")
        need_main(request)
        load(sid)
        with sm() as db:
            if body.profile_id is not None and hw_svc.get(db, body.profile_id) is None:
                return _err(422, "unknown_profile", "Профиль не найден", profile_id=body.profile_id)
            campaign_svc.ensure_meta(db, sid).projection_profile_id = body.profile_id
            db.commit()
        return {"id": sid, "projection_profile_id": body.profile_id}

    # --- settings (G0.2): this computer's, loopback only --------------------------------
    @app.get("/api/settings")
    def settings_get(request: Request):
        need(request, "gm")
        need_main(request)
        with sm() as db:
            return settings_svc.load(db).dump()

    @app.put("/api/settings")
    async def settings_put(request: Request):
        need(request, "gm")
        need_main(request)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError("object expected")
            new = settings_svc.AppSettings.model_validate(settings_svc.upgrade(body))
        except ValidationError as e:
            err = e.errors()[0]
            field = ".".join(str(x) for x in err.get("loc", ()))
            return _err(422, "invalid_settings", f"Неверное значение настройки {field}", field=field)
        except ValueError:
            return _err(422, "invalid_settings", "Неверный формат настроек", field="")
        with sm() as db:
            if hw_svc.get(db, new.hardware.default_profile_id) is None:
                return _err(422, "unknown_profile", "Профиль не найден", profile_id=new.hardware.default_profile_id)
            settings_svc.store(db, new)
            db.commit()
        return new.dump()

    @app.post("/api/settings/reset")
    def settings_reset(request: Request):
        """Back to defaults. Campaigns, saves and hardware profiles are not touched."""
        need(request, "gm")
        need_main(request)
        with sm() as db:
            settings_svc.store(db, settings_svc.AppSettings())
            db.commit()
            return settings_svc.load(db).dump()

    # --- state views ----------------------------------------------------------------
    @app.get("/api/sessions/{sid}/state")
    def gm_state(sid: str, request: Request):
        need(request, "gm")
        return view_for("gm", load(sid))

    @app.get("/api/sessions/{sid}/public-state")
    def public_state(sid: str, request: Request):
        need_main(request)
        return dumps(public_view(load(sid)))

    @app.get("/api/sessions/{sid}/player-state")
    def player_state(sid: str, request: Request):
        need(request, "gm")  # loopback only: the players sit at this computer (ADR-0008)
        return player_view(load(sid))

    @app.get("/api/sessions/{sid}/adventure/saves")
    def adventure_saves(sid: str, request: Request):
        need(request, "gm")
        load(sid)
        with sm() as db:
            return {"slots": list_saves(db, sid)}

    @app.get("/api/sessions/{sid}/saves")
    def saves_list(sid: str, request: Request):
        need(request, "gm")
        load(sid)
        with sm() as db:
            return save_svc.listing(db, sid)

    @app.get("/api/adventures")
    def adventures(request: Request):
        need(request, "gm")
        return {"adventures": scenario_titles()}

    @app.get("/api/sessions/{sid}/remote-state")
    def remote_state(sid: str, request: Request):
        need(request, "gm", "remote")
        return dumps(remote_view(load(sid)))

    @app.post("/api/sessions/{sid}/commands")
    async def command(sid: str, cmd: CommandIn, request: Request):
        p = need(request, "gm", "remote")
        async with lock:  # commit + broadcast in one critical section => ordered delivery
            # The global phone remote controls the ACTIVE campaign only: a delayed or queued command
            # for a campaign that was switched away from is refused (audit G1-06). Checked under the
            # same lock as activation, so no switch can slip in between.
            if p.role == "remote" and sid != get_setting("active_session"):
                return JSONResponse(status_code=409, content={"error": {
                    "code": "campaign_changed", "message": "Кампания сменилась — команда не выполнена"}})
            try:
                result, state, changed, live = await asyncio.to_thread(service.apply, sid, cmd, p)
            except RevisionConflict as c:
                return JSONResponse(status_code=409, content={
                    "error": {"code": "revision_conflict", "message": "Состояние изменилось; получен актуальный снимок"},
                    "state": view_for(p.role, c.state)})
            except SessionNotFound:
                raise HTTPException(404, "Кампания не найдена") from None
            if changed:
                hub.broadcast_state(sid, state)
                for lv in live:
                    hub.broadcast_live(sid, lv.audience, lv.msg)
                await asyncio.to_thread(save_svc.autosave_if_due, sm, sid)  # G0.8 ring, by play time
        return dumps(result)

    @app.get("/api/sessions/{sid}/scenes/{scene_id}/fog.png")
    def fog_png(sid: str, scene_id: str, request: Request):
        need_main(request)
        st = load(sid)
        sc = st.scenes.get(scene_id)
        blind_hidden = st.content_lock is not None and st.content_lock.blind and scene_id != st.published_scene_id
        if sc is None or blind_hidden:  # N5: a scene still ahead of a blind adventure does not exist here
            raise HTTPException(404, "Сцена не найдена")
        with sm() as db:
            row = db.get(FogMaskRow, (sid, scene_id, sc.fog.version))
            png = row.png if row else fog.new_mask(sc.map_w_px, sc.map_h_px)
        return Response(fog.to_rgba_overlay(png), media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.get("/api/sessions/{sid}/dice")
    def dice_history(sid: str, request: Request, limit: int = 30):
        need(request, "gm", "remote")
        with sm() as db:
            rows = db.scalars(select(DiceRollRow).where(DiceRollRow.session_id == sid)
                              .order_by(DiceRollRow.created_at.desc()).limit(max(1, min(limit, 200)))).all()
            return {"rolls": [json.loads(r.result_json) for r in rows]}

    @app.get("/api/sessions/{sid}/events/log")
    def event_log(sid: str, request: Request, limit: int = 50):
        p = need(request, "gm", "remote")
        st = load(sid)
        visible = {e.id: e.name for e in st.events if p.role == "gm" or e.remote}
        with sm() as db:
            rows = db.scalars(select(EventExecutionRow).where(EventExecutionRow.session_id == sid)
                              .order_by(EventExecutionRow.created_at.desc()).limit(max(1, min(limit, 500)))).all()
            return {"executions": [
                {"execution_id": r.execution_id, "event_id": r.definition_id, "name": visible[r.definition_id],
                 "cause": r.cause, "initiator": r.initiator, "revision": r.revision, "created_at": r.created_at}
                for r in rows if r.definition_id in visible]}

    # --- assets & profiles -----------------------------------------------------------
    @app.post("/api/assets")
    async def asset_upload(request: Request, file: UploadFile = File(...)):
        need(request, "gm")
        try:
            data = await asset_svc.read_limited(file)
            row = await asyncio.to_thread(asset_svc.store, sm, assets_dir, file.filename or "map", data)
        except asset_svc.AssetError as e:
            return JSONResponse(status_code=e.status, content={"error": {"code": e.code, "message": e.message}})
        return {"id": row.id, "width": row.width, "height": row.height, "filename": row.filename}

    @app.get("/api/assets")
    def asset_list(request: Request):
        need(request, "gm")
        with sm() as db:
            return {"assets": [{"id": a.id, "filename": a.filename, "width": a.width, "height": a.height}
                               for a in db.scalars(select(AssetRow).order_by(AssetRow.created_at.desc()))]}

    @app.get("/api/assets/{asset_id}")
    def asset_get(asset_id: str, request: Request):
        need_main(request)
        if not ASSET_ID.match(asset_id):
            raise HTTPException(404, "Не найдено")
        with sm() as db:
            row = db.get(AssetRow, asset_id)
        if row is None:
            raise HTTPException(404, "Не найдено")
        try:
            path = asset_svc.path_of(assets_dir, row)
        except asset_svc.AssetError:
            raise HTTPException(404, "Не найдено") from None
        if not path.is_file():
            raise HTTPException(404, "Файл карты отсутствует на диске")
        return FileResponse(path, media_type=row.mime, headers={"Cache-Control": "private, max-age=86400, immutable"})

    @app.get("/api/projection-profiles")
    def profiles(request: Request):
        need(request, "gm")
        with sm() as db:
            rows = db.scalars(select(ProjectionProfileRow).order_by(ProjectionProfileRow.name)).all()
            return {"active": hw.active_id, "profiles": [
                {**json.loads(r.profile_json), "id": r.id, "name": r.name, "updated_at": r.updated_at} for r in rows]}

    # --- library (A1 night slice): GM/author surfaces on the main listener only ----------------
    @app.get("/api/library/packs")
    def library_packs(request: Request):
        need(request, "gm")
        need_main(request)
        from app.storage.db import PackRow
        with sm() as db:
            rows = db.scalars(select(PackRow).order_by(PackRow.id, PackRow.installed_at)).all()
            out = [{"id": r.id, "version": r.version, "enabled": bool(r.enabled), "installed_at": r.installed_at,
                    "title": json.loads(r.manifest_json).get("title"), "in_use": lib_import.uses_of(library, r.id, r.version)}
                   for r in rows]
        return {"packs": [{"id": lib_registry.CORE, "version": lib_registry.CORE_VERSION, "builtin": True}] + out}

    @app.get("/api/library/search")
    def library_search(request: Request, category: str | None = None, context: str | None = None,
                       tags_any: str = "", tags_all: str = "", limit: int = 50):
        need(request, "gm")
        need_main(request)
        items = library.search(category=category, context=context, limit=limit,
                               tags_any=tuple(t for t in tags_any.split(",") if t),
                               tags_all=tuple(t for t in tags_all.split(",") if t))
        return {"assets": [a.public() for a in items]}

    @app.get("/api/library/assets/{ref}")
    def library_asset(ref: str, request: Request, version: str | None = None):
        """Author view of one resource: metadata, licence and provenance — never the file path."""
        need(request, "gm")
        need_main(request)
        a = library.get(ref, version=version)
        if a is None or a.meta.get("fallback_only"):
            return _err(404, "unknown_asset", "Ресурс не найден")
        return {**a.public(), "license": a.meta.get("license"), "provenance": a.meta.get("provenance"),
                "fallback": a.meta.get("fallback"), "sha256": a.sha256}

    @app.get("/api/library/capabilities/{profile}")
    def library_capabilities(profile: str, request: Request):
        need(request, "gm")
        need_main(request)
        from app.content import capabilities
        if profile not in capabilities.PROFILES:
            return _err(404, "unknown_profile", "Нет такого профиля правил")
        return {"profile": profile, "capabilities": capabilities.public_catalog(profile),
                "families": capabilities.FAMILIES}

    @app.get("/api/library/templates")
    def library_templates(request: Request):
        need(request, "gm")
        need_main(request)
        from app.content.templates import public_templates
        return {"templates": public_templates()}

    @app.delete("/api/library/packs/{pack_id}/{version}")
    async def library_remove(pack_id: str, version: str, request: Request):
        need(request, "gm")
        need_main(request)
        try:
            await asyncio.to_thread(lib_import.remove_pack, library, pack_id, version)
        except lib_import.ImportError_ as e:
            pr = e.problems[0]
            return _err(409 if pr.code == "in_use" else 404, pr.code, pr.message)
        return {"removed": f"{pack_id}@{version}"}

    @app.get("/api/library/blob/{sha}")
    def library_blob(sha: str, request: Request):
        """Files by content hash only (opaque: no pack, asset name or path in the URL). Same
        audience as uploaded maps: the main listener; LAN clients never get files."""
        need_main(request)
        if not ASSET_ID.match(sha):
            raise HTTPException(404, "Не найдено")
        a = library.by_sha(sha)
        if a is None or a.path is None or not a.path.is_file():
            raise HTTPException(404, "Не найдено")
        return FileResponse(a.path, media_type=a.mime or "application/octet-stream",
                            headers={"Cache-Control": "private, max-age=86400, immutable"})

    # --- N3/N4 authoring (night slice): GM on this computer only; never to LAN/players ---------------
    def _problems_resp(e) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": {"code": "invalid", "message": "Есть ошибки",
                                                                "params": {}}, "problems": [p.model_dump() for p in e.problems]})

    def author(request: Request) -> None:
        need(request, "gm")
        need_main(request)

    @app.get("/api/tablesets")
    def tablesets_list(request: Request):
        author(request)
        from app.storage.db import TableSetRow, TableSetVersionRow
        with sm() as db:
            rows = db.scalars(select(TableSetRow).order_by(TableSetRow.created_at)).all()
            vers = db.execute(select(TableSetVersionRow.set_id, TableSetVersionRow.n)).all()
        return {"sets": [{"id": r.id, "title": r.title, "problems": json.loads(r.problems_json),
                          "versions": sorted(n for sid, n in vers if sid == r.id)} for r in rows]}

    @app.post("/api/tablesets")
    async def tableset_create(body: DocIn, request: Request):
        author(request)
        return await asyncio.to_thread(authoring.save_set, library, None, body.doc)

    @app.put("/api/tablesets/{set_id}")
    async def tableset_edit(set_id: str, body: DocIn, request: Request):
        author(request)
        try:
            return await asyncio.to_thread(authoring.save_set, library, set_id, body.doc)
        except KeyError:
            return _err(404, "unknown_set", "Набор не найден")

    @app.post("/api/tablesets/{set_id}/publish")
    async def tableset_publish(set_id: str, request: Request):
        author(request)
        from app.content.compose import CompileError
        try:
            return await asyncio.to_thread(authoring.publish_set, library, set_id)
        except KeyError:
            return _err(404, "unknown_set", "Набор не найден")
        except CompileError as e:
            return _problems_resp(e)

    @app.post("/api/tablesets/{set_id}/start")
    async def tableset_start(set_id: str, body: SetStart, request: Request):
        """A new campaign bound to ONE published set version (atomic: a refusal leaves nothing)."""
        author(request)
        try:
            doc, clock = authoring.set_version(library, set_id, body.version)
        except KeyError:
            return _err(404, "unknown_set_version", "Версия набора не найдена")
        missing = authoring.check_lock_installed(library, clock)
        if missing:
            from app.content.compose import CompileError
            return _problems_resp(CompileError(missing))
        async with lock:
            sid = await asyncio.to_thread(create_campaign, body.name, "empty", lock=clock, first_map=doc.maps[0])
        return {"id": sid, "set": set_id, "version": body.version}

    @app.get("/api/authoring/scenarios")
    def drafts_list(request: Request):
        author(request)
        from app.storage.db import ScenarioDraftRow, ScenarioVersionRow
        with sm() as db:
            rows = db.scalars(select(ScenarioDraftRow).order_by(ScenarioDraftRow.created_at)).all()
            vers = db.execute(select(ScenarioVersionRow.draft_id, ScenarioVersionRow.scenario_id)).all()
        return {"drafts": [{"id": r.id, "title": r.title if not r.blind else "Приключение-сюрприз",
                            "origin": r.origin, "blind": bool(r.blind), "problems": len(json.loads(r.problems_json)),
                            "published": sorted(s for d, s in vers if d == r.id)} for r in rows]}

    @app.post("/api/authoring/scenarios")
    async def draft_create(body: DocIn, request: Request):
        author(request)
        return await asyncio.to_thread(authoring.save_draft, library, None, body.doc)

    @app.get("/api/authoring/scenarios/{draft_id}")
    def draft_get(draft_id: str, request: Request):
        author(request)
        from app.storage.db import ScenarioDraftRow
        with sm() as db:
            row = db.get(ScenarioDraftRow, draft_id)
            if row is None:
                return _err(404, "unknown_draft", "Черновик не найден")
            if row.blind:  # N5: content stays hidden until the owner explicitly reveals it
                return _err(403, "blind", "Содержимое скрыто до явного раскрытия")
            return {"id": row.id, "doc": json.loads(row.doc_json), "problems": json.loads(row.problems_json)}

    @app.put("/api/authoring/scenarios/{draft_id}")
    async def draft_edit(draft_id: str, body: DocIn, request: Request):
        author(request)
        try:
            return await asyncio.to_thread(authoring.save_draft, library, draft_id, body.doc)
        except KeyError:
            return _err(404, "unknown_draft", "Черновик не найден")
        except authoring.BlindDraft:
            return _err(403, "blind", "Содержимое скрыто до явного раскрытия")

    @app.post("/api/authoring/scenarios/{draft_id}/publish")
    async def draft_publish(draft_id: str, request: Request):
        author(request)
        from app.content.compose import CompileError
        try:
            return await asyncio.to_thread(authoring.publish_draft, library, draft_id)
        except KeyError:
            return _err(404, "unknown_draft", "Черновик не найден")
        except authoring.BlindDraft:
            return _err(403, "blind", "Содержимое скрыто до явного раскрытия")
        except CompileError as e:
            return _problems_resp(e)

    # --- N5 generator + blind start ---------------------------------------------------------------
    @app.post("/api/generator/preview")
    async def generator_preview(body: GenPreview, request: Request):
        """AUTHOR surface: several seeds side by side, full documents and reports."""
        author(request)
        from app.content.generator import GenerationError, generate, summary

        def run():
            out = []
            for seed in body.seeds:
                try:
                    g = generate(library, {**body.request, "seed": seed})
                    out.append({"seed": seed, "ok": True, "summary": summary(g["doc"]), "doc": g["doc"],
                                "report": g["report"], "attempt": g["attempt"]})
                except GenerationError as e:
                    out.append({"seed": seed, "ok": False, "problems": [p.model_dump() for p in e.problems],
                                "attempts": e.attempts})
            return out
        return {"variants": await asyncio.to_thread(run)}

    @app.post("/api/generator/draft")
    async def generator_draft(body: DocIn, request: Request):
        """AUTHOR surface: keep one generated variant as an ordinary editable draft."""
        author(request)
        from app.content.generator import GenerationError, generate
        try:
            g = await asyncio.to_thread(generate, library, body.doc)
        except GenerationError as e:
            return _problems_resp(e)
        d = await asyncio.to_thread(authoring.save_draft, library, None, g["doc"], "generator")
        return {**d, "report": g["report"], "seed": g["seed"]}

    @app.post("/api/generator/blind")
    async def generator_blind(body: DocIn, request: Request):
        """BLIND path: public parameters in, a campaign id out. The scenario, its seed and the
        validation report stay on the server; the response carries no title, node or map name."""
        author(request)
        import secrets as _secrets
        from app.content.generator import GenerationError, generate
        params = dict(body.doc)
        params.setdefault("seed", _secrets.randbelow(2**31 - 1))
        try:
            g = await asyncio.to_thread(generate, library, params)
        except GenerationError as e:  # refusals describe the request, never a generated scenario
            return _problems_resp(e)
        return await blind_start(g["doc"], "generator", {
            "context": g["doc"]["context"], "length": params.get("length", 4),
            "difficulty": params.get("difficulty", "normal")})

    async def blind_start(doc: dict, origin: str, public: dict):
        """Blind draft -> blind publication -> campaign, as one step: any failure removes what was
        written (no ghost draft/version/campaign) and answers without scenario details."""
        d = await asyncio.to_thread(authoring.save_draft, library, None, doc, origin, True)
        try:
            pub = await asyncio.to_thread(lambda: authoring.publish_draft(library, d["id"], blind_path=True))
            async with lock:
                sid = await asyncio.to_thread(create_campaign, "Приключение-сюрприз", "adventure", pub["scenario_id"],
                                              "free", False)
        except Exception:
            log.exception("blind start failed")  # details stay in the local log, never in the answer
            await asyncio.to_thread(authoring.discard_blind, library, d["id"])
            return _err(500, "blind_publish_failed", "Не удалось подготовить приключение")
        return {"campaign_id": sid, "draft_id": d["id"], "public": public}

    def ai_provider_or_error():
        from app.content import ai
        provider = getattr(app.state, "ai_provider", None)  # tests inject a fake
        if provider is not None:
            return provider, None
        url, model = os.environ.get("TABLEBOUND_AI_URL"), os.environ.get("TABLEBOUND_AI_MODEL")
        if not (url and model):
            return None, _err(409, "ai_disabled", "Локальная модель не настроена")
        try:
            return ai.LoopbackOpenAIProvider(url, model), None
        except ai.ProviderError as e:
            return None, _err(409, e.code, str(e))

    @app.post("/api/ai/blind")
    async def ai_blind(body: DocIn, request: Request):
        """Follow-up E1: AI-filled blind adventure. Public parameters in (context, length, difficulty,
        wish, no_damage), a campaign id out. The model's plan goes through the same compiler, analysis
        and control playthrough as every other path; the document, its report and the model's raw
        answers stay on the server. Playing never needs the runtime again."""
        author(request)
        from app.content import ai
        provider, err = ai_provider_or_error()
        if err is not None:
            return err
        try:
            g = await asyncio.to_thread(ai.ai_generate, library, provider, body.doc)
        except ai.AiRefused as e:  # only stages/codes: the problems may quote the generated plan
            return JSONResponse(status_code=422, content={
                "error": {"code": "ai_refused", "message": "Приключение не прошло проверку; попробуйте ещё раз",
                          "params": {}},
                "attempts": [{"n": a.n, "stage": a.stage} for a in e.attempts]})
        req = ai.AiRequest.model_validate(body.doc)
        return await blind_start(g["doc"], "ai", {"context": req.context, "length": req.length,
                                                 "difficulty": req.difficulty, "no_damage": req.no_damage})

    @app.post("/api/ai/draft")
    async def ai_draft(body: DocIn, request: Request):
        """Opt-in local-model drafting (N6). Off unless TABLEBOUND_AI_URL + TABLEBOUND_AI_MODEL point to an
        OpenAI-compatible runtime on this computer. Produces a DRAFT only (publish is the usual step)."""
        author(request)
        from app.content import ai
        url, model = os.environ.get("TABLEBOUND_AI_URL"), os.environ.get("TABLEBOUND_AI_MODEL")
        provider = getattr(app.state, "ai_provider", None)  # tests inject a fake
        if provider is None:
            if not (url and model):
                return _err(409, "ai_disabled", "Локальная модель не настроена")
            try:
                provider = ai.LoopbackOpenAIProvider(url, model)
            except ai.ProviderError as e:
                return _err(409, e.code, str(e))
        try:
            g = await asyncio.to_thread(ai.ai_generate, library, provider, body.doc)
        except ai.AiRefused as e:
            return JSONResponse(status_code=422, content={
                "error": {"code": "ai_refused", "message": "Черновик от модели не прошёл проверку", "params": {}},
                "problems": [p.model_dump() for p in e.problems],
                "attempts": [{"n": a.n, "stage": a.stage, "problems": a.problems[:5]} for a in e.attempts]})
        d = await asyncio.to_thread(authoring.save_draft, library, None, g["doc"], "ai")
        return {**d, "report": g["report"], "attempts": [{"n": a.n, "stage": a.stage, "latency_s": round(a.latency_s, 2)}
                                                         for a in g["attempts"]]}

    @app.post("/api/authoring/scenarios/{draft_id}/reveal")
    def draft_reveal(draft_id: str, body: Reveal, request: Request):
        """Explicit author action: show the full blind scenario (it stays revealed)."""
        author(request)
        if not body.confirm:
            return _err(400, "confirm_required", "Раскрытие требует явного подтверждения")
        from app.storage.db import ScenarioDraftRow
        with sm() as db:
            row = db.get(ScenarioDraftRow, draft_id)
            if row is None:
                return _err(404, "unknown_draft", "Черновик не найден")
            row.blind = 0
            db.commit()
            return {"id": row.id, "doc": json.loads(row.doc_json), "problems": json.loads(row.problems_json)}

    # --- LAN & GM remote ----------------------------------------------------------------
    def lan_status() -> dict:
        return {"enabled": lan.running, "port": lan.port, "urls": lan.urls() if lan.running else []}

    @app.get("/api/lan")
    def lan_get(request: Request):
        need(request, "gm")
        need_main(request)
        return lan_status()

    @app.post("/api/lan")
    async def lan_set(body: LanToggle, request: Request):
        need(request, "gm")
        need_main(request)
        try:
            await (lan.start() if body.enabled else lan.stop())
        except OSError as e:
            return JSONResponse(status_code=409, content={"error": {"code": "lan_failed", "message": str(e)}})
        return lan_status()

    @app.post("/api/remote/invitations")
    def invite(request: Request):
        need(request, "gm")
        need_main(request)
        if not lan.running:
            return JSONResponse(status_code=409, content={"error": {
                "code": "lan_off", "message": "Сначала включите доступ по локальной сети"}})
        code, expires = auth.create_pairing("remote")
        urls = [f"{u}/remote#pair={code}" for u in lan.urls()]
        return {"expires_at": expires, "urls": urls, "qr_svg": qr_svg(urls[0]) if urls else None}

    @app.get("/api/remote/devices")
    def devices(request: Request):
        need(request, "gm")
        return {"devices": auth.devices()}

    @app.delete("/api/remote/devices/{device_id}")
    async def revoke(device_id: str, request: Request):
        need(request, "gm")
        need_main(request)
        if not await asyncio.to_thread(auth.revoke, device_id):
            raise HTTPException(404, "Устройство не найдено")
        # Hub state belongs to the event loop (audit А-03); under the command lock no command of
        # this device can be in flight while its connections are cut.
        async with lock:
            hub.revoke_device(device_id)
        return {"revoked": device_id}

    # --- follow-up E3: hero phones (one hero of one campaign; host = session control only) ------
    @app.post("/api/hero/invitations")
    def hero_invite(body: HeroInvite, request: Request):
        need(request, "gm")
        need_main(request)
        st = load(body.session_id)
        if st.adventure is None or body.hero_id not in st.adventure.heroes:
            return _err(409, "unknown_hero", "В этой кампании нет такого героя")
        code, expires = auth.create_hero_invite(body.session_id, body.hero_id, body.host)
        urls = [f"{u}/hero#pair={code}" for u in lan.urls()] if lan.running else []
        return {"expires_at": expires, "urls": urls, "qr_svg": qr_svg(urls[0]) if urls else None,
                "lan": lan.running, **({"code": code} if not urls else {})}

    @app.post("/api/hero/pair")
    async def hero_pair(body: PairIn):
        res = await asyncio.to_thread(auth.pair_hero, body.code, body.name)
        if res is None:
            return _err(403, "bad_code", "Код недействителен или устарел — попросите новый QR")
        device_id, token, replaced = res
        for d in replaced:  # the older phone of this hero loses its live socket at once
            hub.revoke_device(d)
        return {"device_id": device_id, "token": token}

    def need_hero(request: Request) -> Principal:
        p = need(request, "hero")
        return p

    @app.get("/api/hero/state")
    def hero_state(request: Request):
        p = need_hero(request)
        from app.adventure.views import hero_view
        return {**hero_view(load(p.session_id), p.hero_id), "host": p.host}

    @app.post("/api/hero/commands")
    async def hero_command(cmd: CommandIn, request: Request):
        """A hero phone's action, always on ITS campaign; the hero id comes from the seat."""
        p = need_hero(request)
        if cmd.type not in HERO_COMMANDS:
            return _err(403, "forbidden", "Команда недоступна телефону героя")
        if "hero_id" in cmd.payload or cmd.type in ("adv.choose", "adv.use", "adv.give"):
            cmd = cmd.model_copy(update={"payload": {**cmd.payload, "hero_id": cmd.payload.get("hero_id", p.hero_id)}})
        sid = p.session_id
        async with lock:
            try:
                result, state, changed, live = await asyncio.to_thread(service.apply, sid, cmd, p)
            except RevisionConflict as c:
                from app.adventure.views import hero_view
                return JSONResponse(status_code=409, content={
                    "error": {"code": "revision_conflict", "message": "Состояние изменилось; получен актуальный снимок"},
                    "state": hero_view(c.state, p.hero_id)})
            except SessionNotFound:
                raise HTTPException(404, "Кампания не найдена") from None
            if changed:
                hub.broadcast_state(sid, state)
                for lv in live:
                    hub.broadcast_live(sid, lv.audience, lv.msg)
                await asyncio.to_thread(save_svc.autosave_if_due, sm, sid)
        return dumps(result)

    @app.get("/api/hero/seats/{sid}")
    def hero_seats(sid: str, request: Request):
        need(request, "gm")
        need_main(request)
        return {"seats": auth.seats(sid)}

    @app.put("/api/hero/seats/{device_id}/host")
    def hero_host(device_id: str, body: HostFlag, request: Request):
        """Grant/revoke host: an explicit action on the PC only. Never automatic."""
        need(request, "gm")
        need_main(request)
        if not auth.set_host(device_id, body.on):
            return _err(404, "unknown_seat", "Телефон героя не найден")
        hub.revoke_device(device_id)  # its socket reconnects with the new rights
        return {"device_id": device_id, "host": body.on}

    @app.post("/api/remote/pair")
    def pair(body: PairIn):
        res = auth.pair(body.code, body.name)
        if res is None:
            return JSONResponse(status_code=403, content={"error": {
                "code": "bad_code", "message": "Код недействителен или устарел — попросите новый QR"}})
        return {"device_id": res[0], "token": res[1]}

    @app.get("/api/remote/me")
    def remote_me(request: Request):
        p = need(request, "remote", "gm")
        return {"device_id": p.device_id, "role": p.role, "session_id": active_session()}

    # --- WebSocket ------------------------------------------------------------------------
    @app.websocket("/ws/sessions/{sid}")
    async def ws(websocket: WebSocket, sid: str, role: str = "display"):
        lan_conn = is_lan(websocket.scope)
        host = websocket.client.host if websocket.client else None
        if role not in ("gm", "display", "remote", "player", "hero") or (lan_conn and role not in ("remote", "hero")) \
                or (role in ("gm", "player") and not _is_loopback(host)):
            await websocket.close(code=4403)
            return
        try:
            service.load(sid)
        except SessionNotFound:
            await websocket.close(code=4404)
            return
        await websocket.accept()
        device_id = None
        hero_id = None
        if role in ("remote", "hero"):  # token in the first message, never in the URL (URLs end up in logs)
            try:
                msg = await asyncio.wait_for(websocket.receive_json(), timeout=5)
            except Exception:
                await websocket.close(code=4401)
                return
            p = auth.resolve(msg.get("token")) if isinstance(msg, dict) and msg.get("type") == "auth" else None
            if p is None or p.role != role or (role == "hero" and p.session_id != sid):
                await websocket.close(code=4401)
                return
            device_id = p.device_id
            hero_id = p.hero_id
        conn = Conn(ws=websocket, role=role, session_id=sid, device_id=device_id, hero_id=hero_id)
        async with lock:  # snapshot and attach atomically: no broadcast can be missed or reordered
            # Revocation takes this lock too: a token checked before a revocation that won the
            # race must not attach afterwards (audit А-03).
            if not await asyncio.to_thread(auth.is_active, device_id):
                await websocket.close(code=4401)
                return
            await hub.attach(conn)
            hub.send(conn, {"type": "hello", "protocol": config.PROTOCOL_VERSION, "role": role})
            hub.send(conn, hub.state_message(role, service.load(sid), hero_id))
            if role == "gm":
                hub.broadcast_displays(sid)
        try:
            while True:
                msg = await websocket.receive_json()
                if not isinstance(msg, dict):
                    continue
                if role == "display" and msg.get("type") == "display_info":
                    conn.display_info = {k: msg.get(k) for k in ("width", "height", "dpr", "label")}
                    hub.broadcast_displays(sid)
                elif msg.get("type") == "ping":
                    hub.send(conn, {"type": "pong"})
        except (WebSocketDisconnect, ValueError, RuntimeError):
            pass
        finally:
            await hub.detach(conn)
            if role == "display":
                hub.broadcast_displays(sid)
            with contextlib.suppress(Exception):
                await websocket.close()

    # --- static ---------------------------------------------------------------------------
    if config.DEMO_ASSETS_DIR.exists():
        app.mount("/assets/demo", StaticFiles(directory=config.DEMO_ASSETS_DIR), name="demo")

    if config.FRONTEND_DIST.exists():
        dist = config.FRONTEND_DIST.resolve()

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith(("api/", "ws/")):
                raise HTTPException(404, "Не найдено")
            f = (dist / path).resolve()
            if path and f.is_file() and dist in f.parents:
                return FileResponse(f)
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return app
