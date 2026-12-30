"""Local media pack endpoints (app.store.media), mounted under /api/v2/media.

  POST /api/v2/media/import     GM on this computer: import the CONFIGURED pack (no path in the request)
  GET  /api/v2/media            GM on this computer: ids, kinds, licences, exportability (no paths)
  GET  /api/v2/media/credits    attribution lines (author, licence, attribution text; no ids, no paths);
                                main listener, or a LAN request carrying a paired device token
  GET  /api/v2/media/{asset_id} the bytes of one asset by id, exact MIME, nosniff; main listener, or a LAN
                                request carrying a paired play device token (Authorization header,
                                app.play.principal)
Without a pack every list is empty and every id answers 404 — the clients show their placeholders.
"""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from app.game import soundpack, stage, voices
from app.services.lan import is_lan
from app.store import media
from app.store.db import Store
from app.store.errors import StoreError


class ImportIn(BaseModel):
    dry_run: bool = False


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "params": {}}})


def build_router(store: Store, principal: Callable[[Request], Any],
                 play_principal: Callable[[Request], Any]) -> APIRouter:
    """``principal``: main.py's resolver (the GM on this computer); ``play_principal``: the play layer's
    resolver (a valid, not revoked play device token -> its principal, otherwise None)."""
    router = APIRouter(prefix="/api/v2/media")
    media.ensure_tables(store)

    def lan_device_missing(request: Request) -> JSONResponse | None:
        """Read access to media bytes / credits: always on the main listener; on the LAN only with a paired
        device token. Anonymous LAN requests are refused."""
        if not is_lan(request.scope) or play_principal(request) is not None:
            return None
        return _err(401, "unauthorized", "Требуется сопряжение устройства")

    def gm_here(request: Request) -> JSONResponse | None:
        if is_lan(request.scope):
            return _err(403, "lan_forbidden", "Недоступно по локальной сети")
        p = principal(request)
        if p is None:
            return _err(401, "unauthorized", "Требуется сопряжение устройства")
        if p.role != "gm":
            return _err(403, "forbidden", "Недостаточно прав")
        return None

    @router.post("/import")
    def media_import(request: Request, body: ImportIn | None = None):
        if (denied := gm_here(request)) is not None:
            return denied
        path = media.default_pack_path()
        if path is None:
            return _err(404, "media_pack_absent", "Локальный набор медиа не настроен; игра работает с заглушками")
        try:
            return media.import_pack(store, path, dry_run=bool(body and body.dry_run))
        except StoreError as e:
            return JSONResponse(status_code=e.status, content=e.body())

    @router.get("")
    def media_list(request: Request, kind: str | None = None):
        if (denied := gm_here(request)) is not None:
            return denied
        return {"media": media.list_media(store, kind)}

    @router.get("/credits")
    def media_credits(request: Request):
        if (denied := lan_device_missing(request)) is not None:
            return denied
        return {"credits": media.credits(store)}

    @router.get("/{asset_id}")
    def media_file(asset_id: str, request: Request):
        if (denied := lan_device_missing(request)) is not None:
            return denied
        if asset_id.startswith(voices.PREVIEW_ID):       # a trial recording: heard on this computer only, never a part of the pack
            trial = None if is_lan(request.scope) else stage.trial_file(asset_id)
            if trial is None:
                return _err(404, "unknown_media", "Медиа не найдено")
            return Response(trial, media_type="audio/wav", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        if asset_id.startswith(soundpack.PREFIX):        # B5.4: the finished set: this computer alone is its source
            sound = None if is_lan(request.scope) else soundpack.find(asset_id)
            if sound is None:
                return _err(404, "unknown_media", "Медиа не найдено")
            return Response(sound, media_type="audio/wav", headers={"Cache-Control": "private, max-age=86400, immutable", "X-Content-Type-Options": "nosniff"})
        dev = play_principal(request) if is_lan(request.scope) else None
        pid = getattr(dev, "playthrough_id", None)
        if getattr(dev, "kind", None) == "hero" and pid \
                and media.scene_art_withheld(store, pid, asset_id):
            return _err(404, "unknown_media", "Медиа не найдено")     # C-SRV-09: same answer as an unknown id
        try:
            path, mime = media.get_file(store, asset_id)
        except StoreError as e:
            return JSONResponse(status_code=e.status, content=e.body())
        return FileResponse(path, media_type=mime, headers={
            "Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})

    return router
