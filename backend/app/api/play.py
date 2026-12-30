"""Play API of rules v2: lobby, pairing (hero / gm_remote), role-filtered views, commands, save/resume, editor
tests and the playthrough WebSocket (ADR-0013). Mounted by main.py next to /api/v2.

REST under /api/v2/play (errors: {"error": {"code", "message", "params"}}):
  computer only (loopback, no token)
    POST   /lobbies                       {campaign_id, version, mode: gm|no_gm|solo}   -> 201 lobby
    PUT    /{pid}/lobby/settings          {hero_count, dice_mode, death_mode, display, figures, voice?, expected_revision?}
    POST   /{pid}/invitations             {role: hero|gm_remote} -> {code, role, expires_at, urls, qr_svg, lan_enabled}
    GET    /{pid}/devices                 DELETE /{pid}/devices/{device_id} (revoke; its sockets close 4401)
    POST   /{pid}/start                   -> lobby (engine start issued once)
    POST   /{pid}/save-and-finish         {expected_revision?}   (409 pending_check / transition_in_progress)
    POST   /{pid}/resume                  {discard_unsaved}      POST /{pid}/exit (no save; the save is untouched)
    POST   /{pid}/table                   {action: place_again | place_ready}   (D2 physical table, computer only)
    POST   /{pid}/control                 {control: pc | phones}  (D1-06 continue a saved solo/no-GM game)
    POST   /test                          {campaign_id, version?, scene_id?, point_id?, heroes[]} -> 201
    DELETE /test/{pid}
  any principal of this playthrough (computer, its paired devices)
    GET    /{pid}/lobby
    POST   /{pid}/seats/{seat}/claim      PUT /{pid}/seats/{seat}/hero {template_id?|class_id, name, description, base_stats}
    POST   /{pid}/seats/{seat}/ready {ready}   POST /{pid}/seats/{seat}/release
    GET    /{pid}/view                    -> {id, mode, test, status, revision, view}
    POST   /{pid}/commands                PlayCommand -> {command_id, status, revision, data, log[, replayed]}
  unauthenticated:  POST /pair {code, name} -> {device_id, token, playthrough_id, role}
  device token:     GET  /me -> {device_id, role, playthrough_id, seat_id}
WebSocket /ws/v2/playthroughs/{pid}: see app.play.hub.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import ipaddress
import weakref
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.game import soundpack, stage
from app.play import db as play_db
from app.play.housekeeping import tidy_on_startup
from app.play.hub import PROTOCOL, PConn, PlayHub, render
from app.play.lobby import Forbidden, Lobby
from app.play.principal import PIN_TTL, Pairing, PlayEngine, PlayPrincipal, command_policy, resolver
from app.play.table import board_for
from app.play.testplay import DebugIn, PlayStore, create_test
from app.services.lan import is_lan, local_interfaces, qr_svg
from app.store.db import Store
from app.store.errors import Conflict, NotFound, StoreError
from app.store.playthroughs import PlayCommand, StaleRevision, audience_for


class LobbyIn(BaseModel):
    campaign_id: str = Field(max_length=96)
    version: int = Field(ge=1)
    mode: str = Field(max_length=16)
    settings: dict | None = None        # D1-07: the launch form's choice, validated before anything is created


class SettingsIn(BaseModel):
    hero_count: int
    dice_mode: str = "digital"
    death_mode: str = "permadeath"
    display: bool = False
    figures: str = "virtual"
    voice: str | None = None            # C-FTS-07: «озвучка / только текст» of this game (validated by the lobby)
    expected_revision: int | None = Field(default=None, ge=0)


class InviteIn(BaseModel):
    role: str = Field(max_length=16)


class PairIn(BaseModel):
    code: str = Field(min_length=6, max_length=100)     # the one-time code, or a six-digit PIN (hero invitations)
    name: str = Field("Телефон", max_length=60)


class ReadyIn(BaseModel):
    ready: bool = True


class SaveIn(BaseModel):
    expected_revision: int | None = Field(default=None, ge=0)


class ResumeIn(BaseModel):
    discard_unsaved: bool = False


class TableIn(BaseModel):
    action: Literal["place_again", "place_ready"]


class ControlIn(BaseModel):
    control: Literal["pc", "phones"]
    again: bool = False                 # phones: hand the heroes out anew (a lost or replaced phone)


class _Denied(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _loopback(host: str | None) -> bool:
    try:
        return host is not None and ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "testclient"


class PlayService:
    """Everything the REST routes and the WebSocket share (thread-safe; store writes under store.lock)."""

    def __init__(self, store: Store, base_principal: Callable[[Request], Any], lan: Any = None) -> None:
        play_db.create_all(store.engine)
        self.store = store
        self.lan = lan
        self.plays = PlayStore(store, engine=PlayEngine())
        # app start (once per create_app): no autosave, so unsaved progress and editor tests do not survive
        self.plays.purge_tests_on_startup()
        self.plays.close_unsaved_on_startup()
        tidy_on_startup(store)                  # C-SRV-10: drop rows nothing can use any more (never a save)
        self.pairing = Pairing(store)
        self.lobby = Lobby(store, self.plays)
        self.hub = PlayHub(self.plays, self._lobby_view_or_none)
        self.plays.engine.online = self.hub.connected          # type: ignore[attr-defined]
        self.principal = resolver(self.pairing, base_principal)

    def _lobby_view_or_none(self, pid: str, who: PlayPrincipal, online: set[str]) -> dict | None:
        try:
            return self.lobby.view(pid, who, online) if self.lobby.exists(pid) else None
        except StoreError:
            return None

    # ------------------------------------------------------------------ access
    def bound(self, who: PlayPrincipal, pid: str) -> dict:
        """The playthrough info if this principal may use it at all."""
        if who.is_device and who.playthrough_id != pid:
            raise _Denied(403, "forbidden", "Устройство сопряжено с другой игрой")
        info, _ = self.plays.load(pid)
        if info["test"] and who.kind != "pc":
            raise _Denied(403, "forbidden", "Тестовое прохождение доступно только в Мастерской")
        if who.kind == "gm_remote" and info["mode"] != "gm":
            raise _Denied(403, "forbidden", "Пульт ведущего работает только в игре с ведущим")
        return info

    def view(self, pid: str, who: PlayPrincipal) -> dict:
        info = self.bound(who, pid)
        info, state = self.plays.load(pid)
        msg = render(self.plays, who, info, state, self.plays.version_of(pid), online=self.hub.connected(pid))
        out = {k: info[k] for k in ("id", "mode", "test", "status", "revision")} | {"view": msg["view"]}
        if info["status"] != "active" and not info["test"]:
            out["has_save"] = self.plays.has_save(pid)      # S1: is there anything to continue a closed game from
        return out

    def command(self, pid: str, cmd: PlayCommand, who: PlayPrincipal, publish: bool = True) -> dict:
        """Apply through the store (revision + idempotency). ``publish=False``: the caller pushes the views
        itself (the WS answers the sender with its result first)."""
        info = self.bound(who, pid)
        _, state = self.plays.load(pid)
        actor = who.store_actor()
        refused = command_policy(actor, cmd.type, cmd.payload, info["mode"], info["test"], state)
        if refused is not None:
            raise _Denied(422 if refused[0] == "invalid_command" else 403, *refused)
        if cmd.type == "start" and not info["test"]:
            raise _Denied(409, "use_lobby_start", "Игра запускается из лобби (POST /api/v2/play/{pid}/start)")
        try:
            res = self.plays.apply(pid, cmd, actor)
        except StaleRevision as e:
            info2, st2 = self.plays.load(pid)
            e.view = render(self.plays, who, info2, st2, self.plays.version_of(pid), online=self.hub.connected(pid))["view"]
            raise
        log = res.get("log") or []
        if publish and res.get("status") == "committed" and not res.get("replayed"):
            self.hub.publish(pid, log=log)
        res = dict(res, _log_all=log) if not publish else res
        if log:
            _, st = self.plays.load(pid)
            aud = audience_for(actor, who.lan, info["mode"], info["test"], st)
            if who.kind == "display":
                aud = type(aud)("public")
            res = dict(res, log=self.plays.read_log(log, st, self.plays.version_of(pid), aud, live=not res.get("replayed"), here=not who.lan))
        return res

    def take_over(self, pid: str, hero: str) -> None:
        """This computer plays on with one hero whose phone is gone, named by the one who asks. Judged now, not when the
        question was shown: a phone that is back keeps its hero. The phone loses the game for good (``Pairing.revoke``),
        so a hero never has two owners; the way back is the ordinary one — save, then hand the heroes to phones again."""
        info, state = self.plays.load(pid)
        ch = (state.get("characters") or {}).get(hero) if hero in (state.get("heroes") or []) else None
        if ch is None:
            raise NotFound("hero_not_found", "Герой не найден", hero=hero)
        if info["test"] or info["mode"] == "solo" or info["status"] != "active":
            raise Conflict("not_a_phone_game", "Герои этой игры сейчас не ведутся с телефонов")
        owner = str(ch.get("controller") or "")
        if owner == "pc":
            return                                      # asked twice: it is done already
        if not owner.startswith("device:"):
            raise Conflict("not_a_phone_game", "Герои этой игры сейчас не ведутся с телефонов")
        if owner in self.hub.connected(pid):
            raise Conflict("hero_back", "Телефон этого героя снова на связи", hero=hero)
        self.give_up(pid, owner[7:])

    def give_up(self, pid: str, device_id: str) -> None:
        """The device leaves the game; its heroes, if any, are the computer's from now on, and every screen sees it."""
        if not self.pairing.revoke(pid, device_id):
            raise NotFound("device_not_found", "Устройство не найдено")
        self.hub.close_device(device_id)
        self.lobby_changed(pid)
        self.hub.publish(pid, force=True)

    def lobby_changed(self, pid: str) -> None:
        self.hub.publish_lobby(pid)
        self.hub.publish_presence(pid)


_SERVICES: "weakref.WeakValueDictionary[str, PlayService]" = weakref.WeakValueDictionary()


def service_for(data_dir: Path | str) -> PlayService | None:
    """The play service of the app bound to this data folder (tests / integrator diagnostics)."""
    return _SERVICES.get(str(Path(data_dir).resolve()))


def build_router(store: Store, principal: Callable[[Request], Any], *, lan: Any = None) -> APIRouter:
    svc = PlayService(store, principal, lan)
    router = APIRouter()
    router.play_service = svc  # type: ignore[attr-defined]
    _SERVICES[str(Path(store.data_dir).resolve())] = svc
    P = "/api/v2/play"

    def handled(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            try:
                return fn(*a, **kw)
            except _Denied as d:
                return JSONResponse(status_code=d.status, content={"error": {
                    "code": d.code, "message": d.message, "params": {}}})
            except StaleRevision as e:
                body = e.body()
                body["error"]["params"]["state"] = e.view
                return JSONResponse(status_code=409, content=body)
            except StoreError as e:
                return JSONResponse(status_code=e.status, content=e.body())
        return wrapper

    def ep(method: str, path: str, **kw):
        deco = getattr(router, method)(P + path, **kw)
        return lambda fn: deco(handled(fn))

    def who(request: Request) -> PlayPrincipal:
        p = svc.principal(request)
        if p is None:
            raise _Denied(401, "unauthorized", "Требуется сопряжение устройства")
        return p

    def pc(request: Request) -> PlayPrincipal:
        if is_lan(request.scope):
            raise _Denied(403, "lan_forbidden", "Недоступно по локальной сети")
        p = who(request)
        if p.kind != "pc":
            raise _Denied(403, "forbidden", "Недостаточно прав")
        return p

    def lobby_out(pid: str, p: PlayPrincipal) -> dict:
        return svc.lobby.view(pid, p, svc.hub.connected(pid))

    # ------------------------------------------------------------ lobby (step 1)
    @ep("post", "/lobbies", status_code=201)
    def lobby_create(body: LobbyIn, request: Request):
        p = pc(request)
        pid = svc.lobby.create(body.campaign_id, body.version, body.mode, body.settings)["playthrough_id"]
        return lobby_out(pid, p)

    @ep("get", "/{pid}/lobby")
    def lobby_get(pid: str, request: Request):
        p = who(request)
        svc.bound(p, pid)
        return lobby_out(pid, p)

    @ep("put", "/{pid}/lobby/settings")
    def lobby_settings(pid: str, body: SettingsIn, request: Request):
        p = pc(request)
        data = body.model_dump()
        exp = data.pop("expected_revision")
        svc.lobby.update_settings(pid, p, data, exp)
        svc.lobby_changed(pid)
        return lobby_out(pid, p)

    @ep("post", "/{pid}/invitations")
    def invite(pid: str, body: InviteIn, request: Request):
        pc(request)
        info, _ = svc.plays.load(pid)
        if info["test"]:
            raise _Denied(403, "forbidden", "Тестовое прохождение не принимает устройства")
        if body.role not in ("hero", "gm_remote"):
            raise _Denied(422, "bad_role", "Роль приглашения: hero или gm_remote")
        if body.role == "gm_remote" and info["mode"] != "gm":
            raise Conflict("gm_remote_needs_gm_mode", "Пульт ведущего доступен только в игре с ведущим")
        if body.role == "hero" and info["mode"] == "solo":
            raise Conflict("solo_no_phones", "В одиночной игре герои ведутся с компьютера")
        code, expires = svc.pairing.create_invite(pid, body.role)
        running = bool(svc.lan is not None and getattr(svc.lan, "running", False))
        bases = svc.lan.urls() if running else []
        urls = [f"{u}/play/join#pair={code}" for u in bases]
        # P7: every address with its own QR and adapter kind (the first is the recommended Wi-Fi/Ethernet one), and
        # the plain page for typing the code by hand
        kinds = {i["address"]: i for i in (local_interfaces() if running else [])}
        alts = []
        for base, url in zip(bases, urls):
            host = base.split("//", 1)[-1].rsplit(":", 1)[0]
            k = kinds.get(host, {})
            alts.append({"url": url, "address": host, "kind": k.get("kind", "other"), "name": k.get("name", ""),
                         "manual_url": f"{base}/phone", "qr_svg": qr_svg(url)})
        pin = svc.pairing.issue_pin(code) if body.role == "hero" else None    # never a remote GM by a PIN
        return {"code": code, "pin": pin, "pin_minutes": PIN_TTL // 60 if pin else None,
                "role": body.role, "expires_at": expires, "urls": urls,
                "qr_svg": alts[0]["qr_svg"] if alts else None, "alternatives": alts,
                "manual_url": alts[0]["manual_url"] if alts else None, "lan_enabled": running}

    @ep("get", "/{pid}/devices")
    def devices(pid: str, request: Request):
        pc(request)
        online = svc.hub.connected(pid)
        return {"devices": [d | {"connected": f"device:{d['id']}" in online} for d in svc.pairing.devices(pid)]}

    @ep("delete", "/{pid}/devices/{device_id}")
    def revoke(pid: str, device_id: str, request: Request):
        pc(request)
        svc.give_up(pid, device_id)
        return {"revoked": device_id}

    @ep("post", "/{pid}/heroes/{hero}/take-over")
    def take_over(pid: str, hero: str, request: Request):
        """The phone of this hero is gone: the computer plays the hero from here on (see ``PlayService.take_over``)."""
        p = pc(request)
        svc.take_over(pid, hero)
        return svc.view(pid, p)

    # ------------------------------------------------------------ pairing
    @ep("post", "/pair")
    def pair(body: PairIn):
        code = body.code.replace(" ", "").strip()
        if code.isdigit() and len(code) == 6:
            res = svc.pairing.pair_pin(code, body.name)
            if res is None:
                raise _Denied(403, "bad_pin", "PIN неверный или устарел — попросите на компьютере новое приглашение")
            return res
        res = svc.pairing.pair(code, body.name)
        if res is None:
            raise _Denied(403, "bad_code", "Код недействителен или устарел — попросите новый QR")
        return res

    @ep("get", "/me")
    def me(request: Request):
        p = who(request)
        if not p.is_device:
            return {"device_id": None, "role": p.kind, "playthrough_id": None, "seat_id": None}
        return {"device_id": p.device_id, "role": p.kind, "playthrough_id": p.playthrough_id, "seat_id": p.seat_id}

    # ------------------------------------------------------------ seats (step 2)
    @ep("post", "/{pid}/seats/{seat}/claim")
    def seat_claim(pid: str, seat: str, request: Request):
        p = who(request)
        svc.bound(p, pid)
        svc.lobby.claim(pid, seat, p)
        svc.lobby_changed(pid)
        return lobby_out(pid, p)

    @ep("post", "/{pid}/seats/{seat}/release")
    def seat_release(pid: str, seat: str, request: Request):
        p = who(request)
        svc.bound(p, pid)
        svc.lobby.release(pid, seat, p)
        svc.lobby_changed(pid)
        return lobby_out(pid, p)

    @ep("put", "/{pid}/seats/{seat}/hero")
    def seat_hero(pid: str, seat: str, body: dict, request: Request):
        p = who(request)
        svc.bound(p, pid)
        svc.lobby.set_hero(pid, seat, p, body)
        svc.lobby_changed(pid)
        return lobby_out(pid, p)

    @ep("post", "/{pid}/seats/{seat}/ready")
    def seat_ready(pid: str, seat: str, body: ReadyIn, request: Request):
        p = who(request)
        svc.bound(p, pid)
        svc.lobby.set_ready(pid, seat, p, body.ready)
        svc.lobby_changed(pid)
        return lobby_out(pid, p)

    @ep("post", "/{pid}/start")
    def start(pid: str, request: Request):
        p = pc(request)
        svc.lobby.start(pid, p)
        svc.lobby_changed(pid)
        svc.hub.publish(pid)
        return lobby_out(pid, p)

    # ------------------------------------------------------------ play
    @ep("get", "/{pid}/view")
    def view(pid: str, request: Request):
        return svc.view(pid, who(request))

    @ep("post", "/{pid}/commands")
    def command(pid: str, cmd: PlayCommand, request: Request):
        return svc.command(pid, cmd, who(request))

    @ep("get", "/{pid}/sound")
    def sound(pid: str, request: Request):
        """B5.4: the common sounds of the set this game sounds with (a fight, a step, the dice) and how they are mixed. The sounds
        of the story come with what is told, never ahead of it. This computer only."""
        pc(request)
        _, state = svc.plays.load(pid)
        s = soundpack.for_game(store.data_dir, pid, svc.plays.version_of(pid)["campaign"]["id"])
        return {"pack": None} if s is None or not state else s.common()

    @ep("post", "/{pid}/save-and-finish")
    def save(pid: str, body: SaveIn, request: Request):
        p = pc(request)
        try:
            res = svc.plays.save_and_finish(pid, body.expected_revision)
        except StaleRevision as e:
            info, st = svc.plays.load(pid)
            e.view = render(svc.plays, p, info, st, svc.plays.version_of(pid), online=svc.hub.connected(pid))["view"]
            raise
        svc.hub.publish(pid, force=True)
        return res

    @ep("post", "/{pid}/resume")
    def resume(pid: str, body: ResumeIn, request: Request):
        p = pc(request)
        handed = svc.lobby.complete_handover(pid)   # D1-06: phones took the existing heroes -> controllers in the save
        res = svc.plays.resume(pid, discard_unsaved=body.discard_unsaved)
        if handed:
            svc.lobby_changed(pid)              # the phones leave their hand-over screen
        if res["resumed"]:                      # S1: a repeated request finds the game running and disturbs nothing
            board_for(svc.plays).new_entry(pid)     # D2: physical figures are placed again after a resume
            svc.hub.told(pid, stage.tellings(svc.plays.load(pid)[1]))    # B5.4: what stands on the screen is not said once more
            svc.hub.publish(pid)
        return svc.view(pid, p)

    @ep("post", "/{pid}/control")
    def control(pid: str, body: ControlIn, request: Request):
        """D1-06: before continuing a saved solo / no-GM game the computer chooses who controls the heroes
        (this computer or phones). Only the computer; never during a running game; the game state is untouched
        except the controllers (see Lobby.switch_control)."""
        p = pc(request)
        res = svc.lobby.switch_control(pid, p, body.control, body.again)
        for device_id in res["revoked"]:
            svc.hub.close_device(device_id)
        svc.lobby_changed(pid)
        return {"mode": res["mode"], "lobby_status": res["status"], "revoked": len(res["revoked"])}

    @ep("post", "/{pid}/table")
    def table(pid: str, body: TableIn, request: Request):
        """D2: «repeat placement» / «table ready» from the computer only; presentation, not game state."""
        p = pc(request)
        info, state = svc.plays.load(pid)
        if info["test"]:
            raise _Denied(403, "forbidden", "Тестовое прохождение не управляет столом")
        b = board_for(svc.plays)
        (b.place_again if body.action == "place_again" else b.ready)(pid, state.get("scene"))
        svc.hub.publish(pid, force=True)
        return svc.view(pid, p)

    @ep("post", "/{pid}/exit")
    def exit_(pid: str, request: Request):
        pc(request)
        info, _ = svc.plays.load(pid)
        if info["test"]:
            svc.plays.discard_test(pid)
            svc.hub.close_playthrough(pid)
            return {"exited": pid, "saved": False, "discarded": True}
        svc.plays.exit_unsaved(pid)
        save_ = svc.plays.get_save(pid)
        svc.hub.close_playthrough(pid)
        return {"exited": pid, "saved": False, "last_save": None if save_ is None else
                {"revision": save_["revision"], "saved_at": save_["saved_at"]}}

    # ------------------------------------------------------------ editor test (Workshop debug)
    @ep("post", "/test", status_code=201)
    def test_create(body: DebugIn, request: Request):
        p = pc(request)
        info = create_test(store, svc.plays, body)
        return svc.view(info["id"], p)

    @ep("delete", "/test/{pid}")
    def test_delete(pid: str, request: Request):
        pc(request)
        svc.plays.discard_test(pid)
        svc.hub.close_playthrough(pid)
        return {"deleted": pid}

    # ------------------------------------------------------------ WebSocket
    @router.websocket("/ws/v2/playthroughs/{pid}")
    async def ws(websocket: WebSocket, pid: str):
        lan = is_lan(websocket.scope)
        host = websocket.client.host if websocket.client else None
        try:
            info, _ = await asyncio.to_thread(svc.plays.load, pid)
        except NotFound:
            await websocket.close(code=4404)
            return
        await websocket.accept()
        try:
            msg = await asyncio.wait_for(websocket.receive_json(), timeout=5)
        except Exception:
            await websocket.close(code=4401)
            return
        if not isinstance(msg, dict) or msg.get("type") != "auth":
            await websocket.close(code=4401)
            return
        token = msg.get("token")
        p: PlayPrincipal | None
        if token:
            p = await asyncio.to_thread(svc.pairing.resolve, str(token), lan)
            if p is None or p.playthrough_id != pid:
                await websocket.close(code=4401)
                return
        elif lan or not _loopback(host):
            await websocket.close(code=4401)
            return
        else:
            p = PlayPrincipal("display" if msg.get("as") == "display" else "pc", False)
        if (info["test"] and p.kind != "pc") or (p.kind == "gm_remote" and info["mode"] != "gm"):
            await websocket.close(code=4403)
            return
        since = msg.get("log_since")      # F09: a reconnecting client's last log seq (optional)
        since = since if isinstance(since, int) and not isinstance(since, bool) and since >= 0 else None
        # F15: the cursor is known before the socket joins the broadcast, and the socket only receives pushes after
        # its first resync (no view before hello / before the revocation check, no push that eats the cursor)
        conn = PConn(who=p, pid=pid, loop=asyncio.get_running_loop(), log_cursor=since, ready=False)
        svc.hub.attach(conn)
        if not await asyncio.to_thread(svc.pairing.is_active, p.device_id):   # revoked meanwhile
            svc.hub.detach(conn)
            await websocket.close(code=4401)
            return

        async def initial() -> None:
            conn.push({"type": "hello", "protocol": PROTOCOL, "role": p.kind, "playthrough_id": pid,
                       "device_id": p.device_id, "seat_id": p.seat_id})
            lv = await asyncio.to_thread(svc._lobby_view_or_none, pid, p, svc.hub.connected(pid))
            if lv is not None:
                conn.push({"type": "lobby", "lobby": lv})
            if p.kind == "hero":      # before the news they may hold back
                conn.push(svc.hub.maps_message(pid))
            await resync(since)

        async def resync(since_seq: int | None = None) -> None:
            # F09: the hub renders, adds the log this socket has not had and moves its cursor under one lock
            try:
                await asyncio.to_thread(svc.hub.resync, conn, since_seq)
            except StoreError as e:
                conn.push({"type": "error", "error": e.body()["error"]})

        async def sender() -> None:
            while True:
                out = await conn.queue.get()
                if out.get("type") == "_close":
                    with contextlib.suppress(Exception):
                        await websocket.close(code=out.get("code", 4401))
                    return
                await websocket.send_json(out)

        async def receiver() -> None:
            while True:
                m = await websocket.receive_json()
                if not isinstance(m, dict):
                    continue
                t = m.get("type")
                if t == "ping":
                    conn.push({"type": "pong"})
                elif t == "resync":
                    await resync()
                elif t == "stage":
                    svc.hub.show(conn, m.get("shown"))
                elif t == "sound":
                    svc.hub.sound(conn, m.get("can"), m.get("take"))
                elif t == "said":
                    svc.hub.said(conn, m.get("play"))
                elif t == "command":
                    await ws_command(m.get("command"))

        async def ws_command(raw: Any) -> None:
            try:
                cmd = PlayCommand.model_validate(raw)
            except Exception:
                conn.push({"type": "error", "error": {"code": "invalid_command", "message": "Неверная команда",
                                                      "params": {}}})
                return
            try:
                res = await asyncio.to_thread(svc.command, pid, cmd, p, False)
                full = res.pop("_log_all", [])
                conn.push({"type": "result", "result": res})
                if res.get("status") == "committed" and not res.get("replayed"):
                    await asyncio.to_thread(svc.hub.publish, pid, full)
            except _Denied as d:
                conn.push({"type": "error", "error": {"code": d.code, "message": d.message, "params": {}}})
            except StaleRevision as e:
                body = e.body()["error"]
                body["params"]["state"] = e.view
                conn.push({"type": "error", "error": body})
            except StoreError as e:
                conn.push({"type": "error", "error": e.body()["error"]})

        async def watcher() -> None:
            while True:
                await asyncio.sleep(1.5)
                rev = await asyncio.to_thread(svc.hub.revision, pid)
                if rev is None:
                    conn.push({"type": "_close", "code": 4410})
                    return
                if rev > conn.last_revision:
                    await resync()

        tasks: list[asyncio.Task] = []
        try:
            await initial()
            await asyncio.to_thread(svc.lobby_changed, pid)     # others see this seat online
            tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver()), asyncio.create_task(watcher())]
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                with contextlib.suppress(WebSocketDisconnect, RuntimeError, ValueError, asyncio.CancelledError):
                    t.result()
        except (WebSocketDisconnect, RuntimeError, ValueError):
            pass
        finally:
            for t in tasks:
                t.cancel()
            svc.hub.detach(conn)
            with contextlib.suppress(Exception):
                await asyncio.to_thread(svc.lobby_changed, pid)
            with contextlib.suppress(Exception):
                await websocket.close()

    return router
