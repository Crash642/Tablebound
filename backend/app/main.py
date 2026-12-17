"""FastAPI entry point: `uvicorn app.main:create_app --factory` (see scripts/run.ps1).

No app is created at import time, so importing this module (e.g. in tests) never touches data/.
All persistent data lives in the format-2 store `tablebound2.db` (ADR-0012); a prototype `tabletop.db`
in the data folder is only detected and reported (/api/v2/store, /api/v2/legacy), never opened.

Roles (ADR-0003, ADR-0005):
  main listener (127.0.0.1)  loopback client -> GM; WS role=display -> public view only
  LAN listener (explicit)    only paired devices with a token -> role of the device

Routes here are the kept infrastructure: health, settings, uploaded map assets, projection profiles, the
projection table session (calibration / blackout / test pattern for /display and Settings → Projector),
LAN and device pairing. The game is /api/v2 (store, workshop, playthroughs) and /api/v2/play.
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

from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from app import config
from app.api import media as api_media
from app.api import play as api_play
from app.api import v2 as api_v2
from app.domain.dice import Rng, system_rng
from app.domain.state import SessionState, public_view, snapshot_json
from app.realtime.hub import Conn, Hub, view_for
from app.services import assets as asset_svc
from app.services import hardware as hw_svc
from app.services import settings as settings_svc
from app.services.auth import AuthService
from app.services.commands import (
    GM, CommandIn, CommandService, Principal, RevisionConflict, SessionNotFound, dumps,
)
from app.services.guard import LOOPBACK_HOSTS, LocalGuard
from app.services.handlers import HANDLERS
from app.services.firewall import Firewall
from app.services.lan import LanServer, is_lan, qr_svg
from app.storage import instance_lock
from app.storage.db import AssetRow, ProjectionProfileRow, SessionRow
from app.store.db import open_store

log = logging.getLogger("tablebound")
ASSET_ID = re.compile(r"^[0-9a-f]{64}$")
TABLE_SESSION = config.DEFAULT_SESSION_ID


def _is_loopback(host: str | None) -> bool:
    try:
        return host is not None and ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "testclient"  # Starlette TestClient


def _err(status: int, code: str, message: str, **params) -> JSONResponse:
    """Errors carry a code (+ params) the client translates; message is the Russian fallback (G0.1)."""
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "params": params}})


class LanToggle(BaseModel):
    enabled: bool


class PairIn(BaseModel):
    code: str = Field(min_length=8, max_length=100)
    name: str = Field("Телефон", max_length=60)


def create_app(data_dir: Path | None = None, rng: Rng | None = None,
               lan_host: str | None = None, lan_port: int | None = None,
               allowed_hosts: frozenset[str] = LOOPBACK_HOSTS, firewall: Firewall | None = None) -> FastAPI:
    if data_dir is None:  # the real data folder (desktop app, dev server): one TABLEBOUND per folder,
        instance_lock.acquire(config.DATA_DIR)  # taken before the store is opened or created
    data_dir = Path(data_dir or config.DATA_DIR)
    store2 = open_store(data_dir, builtin=True)  # rules v2 format-2 store (tablebound2.db); the instance lock above covers it
    sm = store2.sm
    hw = hw_svc.Hardware()
    service = CommandService(sm, HANDLERS, rng or system_rng(), hw)
    auth = AuthService(sm)
    hub = Hub()
    lock = asyncio.Lock()
    assets_dir = data_dir / "assets"

    def table_session() -> str:
        """The one projection table session of this data folder (created on first use)."""
        with sm() as db:
            if db.get(SessionRow, TABLE_SESSION) is None:
                db.add(SessionRow(id=TABLE_SESSION, revision=0, state_json=snapshot_json(SessionState())))
                db.commit()
        return TABLE_SESSION

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        table_session()
        with sm() as db:  # active calibration: global default -> built-in (G0.3)
            hw.resolve(db)
        yield
        await lan.stop()
        store2.close()  # close SQLite connections: the WAL is checkpointed on exit

    app = FastAPI(title="Tablebound", version="0.2.0", lifespan=lifespan)
    app.add_middleware(LocalGuard, allowed_hosts=allowed_hosts)  # DNS rebinding + cross-site requests
    lan = LanServer(app, host=lan_host or os.environ.get("TABLETOP_LAN_HOST", "0.0.0.0"),
                    port=lan_port or int(os.environ.get("TABLETOP_LAN_PORT", "8001")),
                    firewall=firewall if firewall is not None else Firewall())
    app.state.service, app.state.hub, app.state.auth, app.state.lan = service, hub, auth, lan
    app.state.store = store2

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

    # rules v2 API (the prototype file is never opened, so it can be archived while the app runs)
    play_router = api_play.build_router(store2, principal_http, lan=lan)
    play_svc = play_router.play_service  # one playthrough store + command policy for /api/v2 and /api/v2/play
    app.include_router(api_v2.build_router(store2, principal_http, playthroughs=play_svc.plays,
                                           lobby_exists=play_svc.lobby.exists))
    app.include_router(api_media.build_router(store2, principal_http, play_principal=play_svc.principal))  # optional local media pack
    app.include_router(__import__("app.api.v2_extra", fromlist=["build_router"]).build_router(store2, principal_http, hardware=hw))
    app.include_router(play_router)

    def need_main(request: Request) -> None:
        if is_lan(request.scope):
            raise HTTPException(403, "Недоступно по локальной сети")

    def load(sid: str) -> SessionState:
        try:
            return service.load(sid)
        except SessionNotFound:
            raise HTTPException(404, "Сессия стола не найдена") from None

    # --- basic ---------------------------------------------------------------------
    @app.get("/api/health")
    def health():
        return {"status": "ok", "protocol": config.PROTOCOL_VERSION}

    @app.get("/api/active")
    def active(request: Request):
        """The projection table session (/display, Settings → Projector)."""
        need_main(request)
        return {"session_id": table_session()}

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
        """Back to defaults. Game data and hardware profiles are not touched."""
        need(request, "gm")
        need_main(request)
        with sm() as db:
            settings_svc.store(db, settings_svc.AppSettings())
            db.commit()
            return settings_svc.load(db).dump()

    # --- projection table session -----------------------------------------------------
    @app.get("/api/sessions/{sid}/state")
    def gm_state(sid: str, request: Request):
        need(request, "gm")
        return view_for("gm", load(sid))

    @app.get("/api/sessions/{sid}/public-state")
    def public_state(sid: str, request: Request):
        need_main(request)
        return dumps(public_view(load(sid)))

    @app.get("/api/sessions/{sid}/remote-state")
    def remote_state(sid: str, request: Request):
        need(request, "gm", "remote")
        return view_for("remote", load(sid))

    @app.post("/api/sessions/{sid}/commands")
    async def command(sid: str, cmd: CommandIn, request: Request):
        p = need(request, "gm", "remote")
        async with lock:  # commit + broadcast in one critical section => ordered delivery
            try:
                result, state, changed, live = await asyncio.to_thread(service.apply, sid, cmd, p)
            except RevisionConflict as c:
                return JSONResponse(status_code=409, content={
                    "error": {"code": "revision_conflict", "message": "Состояние изменилось; получен актуальный снимок"},
                    "state": view_for(p.role, c.state)})
            except SessionNotFound:
                raise HTTPException(404, "Сессия стола не найдена") from None
            if changed:
                hub.broadcast_state(sid, state)
                for lv in live:
                    hub.broadcast_live(sid, lv.audience, lv.msg)
        return dumps(result)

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

    # --- LAN & paired devices -------------------------------------------------------------
    def lan_status() -> dict:
        return lan.status()   # D20: state + addresses + diagnosis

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
        return await asyncio.to_thread(lan_status)   # the self-check connects: keep the loop free

    @app.post("/api/lan/firewall")
    async def lan_firewall(request: Request):
        """P0-LAN: on the GM's explicit click, ask Windows (UAC) for ONE inbound rule for this program, TCP, local
        subnet only. Loopback GM only; never from a phone; the firewall itself stays on."""
        need(request, "gm")
        need_main(request)
        result = await asyncio.to_thread(lan.firewall.allow)
        status = await asyncio.to_thread(lan_status)
        return {"result": result, "lan": status}

    @app.post("/api/remote/invitations")
    def invite(request: Request):
        need(request, "gm")
        need_main(request)
        if not lan.running:
            return JSONResponse(status_code=409, content={"error": {
                "code": "lan_off", "message": "Сначала включите доступ по локальной сети"}})
        code, expires = auth.create_pairing("remote")
        return {"code": code, "expires_at": expires, "urls": lan.urls(),
                "qr_svg": qr_svg(lan.urls()[0]) if lan.urls() else None}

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
        return {"device_id": p.device_id, "role": p.role, "session_id": table_session()}

    # --- WebSocket of the table session -------------------------------------------------
    @app.websocket("/ws/sessions/{sid}")
    async def ws(websocket: WebSocket, sid: str, role: str = "display"):
        lan_conn = is_lan(websocket.scope)
        host = websocket.client.host if websocket.client else None
        if role not in ("gm", "display", "remote") or (lan_conn and role != "remote") \
                or (role == "gm" and not _is_loopback(host)):
            await websocket.close(code=4403)
            return
        try:
            service.load(sid)
        except SessionNotFound:
            await websocket.close(code=4404)
            return
        await websocket.accept()
        device_id = None
        if role == "remote":  # token in the first message, never in the URL (URLs end up in logs)
            try:
                msg = await asyncio.wait_for(websocket.receive_json(), timeout=5)
            except Exception:
                await websocket.close(code=4401)
                return
            p = auth.resolve(msg.get("token")) if isinstance(msg, dict) and msg.get("type") == "auth" else None
            if p is None or p.role != "remote":
                await websocket.close(code=4401)
                return
            device_id = p.device_id
        conn = Conn(ws=websocket, role=role, session_id=sid, device_id=device_id)
        async with lock:  # snapshot and attach atomically: no broadcast can be missed or reordered
            # Revocation takes this lock too: a token checked before a revocation that won the
            # race must not attach afterwards (audit А-03).
            if not await asyncio.to_thread(auth.is_active, device_id):
                await websocket.close(code=4401)
                return
            await hub.attach(conn)
            hub.send(conn, {"type": "hello", "protocol": config.PROTOCOL_VERSION, "role": role})
            hub.send(conn, hub.state_message(role, service.load(sid)))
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
