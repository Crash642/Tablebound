"""FastAPI entry point: `uvicorn app.main:create_app --factory` (see scripts/run.ps1).

No app is created at import time, so importing this module (e.g. in tests) never touches data/.
"""

from __future__ import annotations

import asyncio
import ipaddress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.domain.state import MapPlacement, Scene, SessionState, Vec, public_view
from app.realtime.hub import Conn, Hub
from app.services.commands import CommandIn, CommandService, RevisionConflict, dumps
from app.storage.db import make_sessionmaker


def _demo_state() -> SessionState:
    """Initial session: the original synthetic demo map (scripts/make_demo_map.py), dark display."""
    w, h, cell = 2100, 1400, 70
    scene = Scene(
        id="demo-crypt",
        name="Демо: склеп",
        map_url="/assets/demo/crypt.png",
        map_w_px=w,
        map_h_px=h,
        placement=MapPlacement(center_mm=Vec(x=450, y=250), anchor_map_px=Vec(x=w / 2, y=h / 2)),
    )
    scene.grid.map_cell_px = cell
    return SessionState(scenes={scene.id: scene}, working_scene_id=scene.id)


def _is_loopback(host: str | None) -> bool:
    try:
        return host is not None and ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "testclient"  # Starlette TestClient


def create_app(data_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="Tabletop Engine", version="0.0.1")
    service = CommandService(make_sessionmaker(data_dir or config.DATA_DIR), _demo_state)
    hub = Hub()
    lock = asyncio.Lock()
    app.state.service, app.state.hub = service, hub

    def require_gm(request: Request) -> None:
        # M0/M1: GM = the local machine. LAN remote access gets its own token scheme (M1-14).
        if not _is_loopback(request.client.host if request.client else None):
            raise HTTPException(403, "GM access is local-only")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "protocol": config.PROTOCOL_VERSION}

    @app.get("/api/sessions/{sid}/state")
    def gm_state(sid: str, request: Request):
        require_gm(request)
        return dumps(service.load(sid))

    @app.get("/api/sessions/{sid}/public-state")
    def public_state(sid: str):
        return dumps(public_view(service.load(sid)))

    @app.post("/api/sessions/{sid}/commands")
    async def command(sid: str, cmd: CommandIn, request: Request):
        require_gm(request)
        async with lock:
            try:
                result, state, changed = service.apply(sid, cmd)
            except RevisionConflict as c:
                return JSONResponse(status_code=409, content={
                    "error": {"code": "revision_conflict", "message": "Состояние изменилось; получите snapshot"},
                    "state": dumps(c.state)})
        if changed:
            await hub.broadcast_state(sid, state)
        return dumps(result)

    @app.websocket("/ws/sessions/{sid}")
    async def ws(websocket: WebSocket, sid: str, role: str = "display"):
        if role not in ("gm", "display"):
            await websocket.close(code=4400)
            return
        if role == "gm" and not _is_loopback(websocket.client.host if websocket.client else None):
            await websocket.close(code=4403)
            return
        await websocket.accept()
        conn = Conn(ws=websocket, role=role, session_id=sid)  # type: ignore[arg-type]
        hub.conns.add(conn)
        try:
            await websocket.send_json({"type": "hello", "protocol": config.PROTOCOL_VERSION, "role": role})
            await websocket.send_json(hub.message_for(conn.role, service.load(sid)))
            if role == "gm":
                await hub.broadcast_displays(sid)
            while True:
                msg = await websocket.receive_json()
                if role == "display" and msg.get("type") == "display_info":
                    conn.display_info = {k: msg.get(k) for k in ("width", "height", "dpr", "label")}
                    await hub.broadcast_displays(sid)
                elif msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            hub.conns.discard(conn)
            if role == "display":
                await hub.broadcast_displays(sid)

    if config.DEMO_ASSETS_DIR.exists():
        app.mount("/assets/demo", StaticFiles(directory=config.DEMO_ASSETS_DIR), name="demo")

    if config.FRONTEND_DIST.exists():
        app.mount("/static-app", StaticFiles(directory=config.FRONTEND_DIST), name="dist")

        @app.get("/{path:path}")
        def spa(path: str):
            f = (config.FRONTEND_DIST / path).resolve()
            if path and f.is_file() and config.FRONTEND_DIST.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(config.FRONTEND_DIST / "index.html")

    return app



