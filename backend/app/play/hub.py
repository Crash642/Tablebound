"""Role-filtered playthrough push over WebSocket ``/ws/v2/playthroughs/{pid}`` (ADR-0013).

Connection
  1. client connects; within 5 s it sends ``{"type": "auth", "token": <device token> | null, "as": "pc" | "display"}``.
     LAN: a valid hero / gm_remote token bound to this playthrough is required (else close 4401); ``as`` is ignored.
     Loopback without a token: ``as=display`` -> display (public view), otherwise the computer (``pc``).
     Editor tests: only ``pc`` on loopback (else 4403). Unknown playthrough: 4404.
  2. server sends ``hello``, then ``lobby`` (while a lobby exists) and the current ``view`` (reconnect = the
     same, so a reconnecting phone gets its own seat back with the current pending check).
Server -> client
  {"type": "hello", "protocol": "play-1", "role", "playthrough_id", "device_id", "seat_id"}
  {"type": "view", "revision", "status", "view", "log"}     # view = gm_view | public_view | hero_view (+ remote)
  {"type": "lobby", "lobby"}                                # lobby view as this principal may see it
  {"type": "result", "result"}                              # answer to a WS command (same shape as REST)
  {"type": "error", "error": {"code", "message", "params"}}
  {"type": "pong"}
Client -> server
  {"type": "command", "command": {"command_id", "type", "expected_revision", "payload"}}
  {"type": "resync"}   {"type": "ping"}
Revocation closes the socket with 4401. Pings, resyncs and idle never write to the database; views are sent
only when the revision moved past what this connection already has (or on resync / reconnect).
A light watcher reads only the revision column (1.5 s) so commands sent through other routes
(/api/v2/playthroughs/...) are pushed too.
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from app.play.principal import PlayPrincipal
from app.play.table import board_for, table_block
from app.store.playthroughs import Audience, Playthroughs, audience_for, visible_log

PROTOCOL = "play-1"


def audience_of(who: PlayPrincipal, info: dict, state: dict) -> Audience:
    if who.kind == "display":
        return Audience("public")
    return audience_for(who.store_actor(), who.lan, info["mode"], info["test"], state)


def remote_block(version: dict, state: dict) -> dict:
    """Extra data for the GM remote: what it may trigger / acknowledge. GM-entitled, no full state dump."""
    camp = version.get("campaign") or {}
    defs = version.get("defs") or {}
    scene = next((s for s in camp.get("scenes", []) if s.get("id") == state.get("scene")), None) or {}
    pause = state.get("pause")
    return {"events": [{"id": k, "name": (defs.get(k) or {}).get("name", k), "category": (defs.get(k) or {}).get("category")}
                       for k in _upcoming(camp, scene, state)],
            "triggers": [_trigger_info(t, scene, camp, defs, state) for t in scene.get("triggers", [])],
            "pause": {"kind": pause.get("kind"), "id": pause.get("id"), "awaiting": list(pause.get("awaiting") or [])}
            if isinstance(pause, dict) else None,
            "enemy_control": (state.get("enemy_control") or {}).get("mode"),
            "enemy_control_requested": (state.get("enemy_control") or {}).get("requested")}


def _upcoming(camp: dict, scene: dict, state: dict, n: int = 5) -> list[str]:
    """C-FTS-04: the events the GM may run now — the next unused ones of this scene's pool, then of the global pool
    (the same prepared order the engine draws from), never every event definition of the campaign."""
    pools = (state.get("events") or {}).get("pools") or {}
    out: list[str] = []
    for key, pool in ((f"scene:{scene.get('id')}", scene.get("event_pool")), ("global", camp.get("global_events"))):
        st = pools.get(key)
        if st:
            if st.get("exhausted"):
                continue
            used = set(st.get("used") or [])
            nxt = [e for e in (st.get("order") or [])[st.get("cursor") or 0:] if e not in used][:n]
        else:
            nxt = list((pool or {}).get("events") or [])[:n]
        out += [e for e in nxt if e not in out]
    return out


def _name(defs: dict, ref: Any) -> str | None:
    d = defs.get(ref) if isinstance(ref, str) else None
    return (d or {}).get("name") if isinstance(d, dict) else None


def _trigger_info(t: dict, scene: dict, camp: dict, defs: dict, state: dict) -> dict:
    """C-FTS-03/04: what a prepared trigger does, in names the GM can read (no internal ids on screen)."""
    fired = ((state.get("world") or {}).get("triggers") or {}).get("fired") or {}
    ops = []
    for o in t.get("ops") or []:
        k = o.get("op")
        item: dict[str, Any] = {"op": k}
        if k == "start_quest":
            item["name"] = _name(defs, o.get("quest"))
        elif k == "spawn_encounter":
            item["name"] = _name(defs, o.get("encounter"))
        elif k in ("give_item", "apply_effect", "remove_effect"):
            item["name"] = _name(defs, o.get("item") or o.get("effect"))
        elif k == "narrate":
            item["text"] = ((camp.get("texts") or {}).get(o.get("text_id")) or "")[:160] or None
        elif k == "reveal_area":
            item["area"] = o.get("area")
        ops.append(item)
    obj = next((p for p in scene.get("placements") or [] if p.get("id") == t.get("object_id")), None)
    return {"id": t.get("id"), "source": t.get("source"), "once": t.get("once", True),
            "used": bool(fired.get(f"{scene.get('id')}:{t.get('id')}")),
            "object": _name(defs, (obj or {}).get("ref")) if obj else None, "ops": ops}


def _display(plays: Playthroughs) -> dict:
    from app.services import settings as settings_svc
    try:
        with plays.store.sm() as db:
            return settings_svc.display_block(db)
    except Exception:          # settings never block a game view: the defaults apply
        return settings_svc.Gameplay().model_dump(mode="json")


def render(plays: Playthroughs, who: PlayPrincipal, info: dict, state: dict, version: dict,
           log: list[dict] | None = None) -> dict:
    aud = audience_of(who, info, state)
    view = plays.role_view(state, version, aud)
    # the GM remote phone, and (D3, C-FTS-03) the GM at the computer: prepared triggers/events with readable names
    if info["mode"] == "gm" and ((who.kind == "gm_remote" and not info["test"]) or (who.kind == "pc" and aud.kind == "gm")):
        view = dict(view, remote=remote_block(version, state))
    view = dict(view, display=_display(plays))     # D19/D22: the computer's shared display settings
    view = dict(view, table=table_block(plays, info["id"], state))   # D2: figures + placement (public, no secrets)
    return {"type": "view", "revision": info["revision"], "status": info["status"], "view": view,
            "log": visible_log(log or [], aud)}


@dataclass(eq=False)
class PConn:
    who: PlayPrincipal
    pid: str
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    last_revision: int = -1

    def push(self, msg: dict) -> None:
        try:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, msg)
        except RuntimeError:      # loop closed: the connection is gone
            pass


class PlayHub:
    def __init__(self, plays: Playthroughs, lobby_view: Callable[[str, PlayPrincipal, set[str]], dict | None]):
        self.plays = plays
        self.lobby_view = lobby_view
        self._lock = threading.Lock()
        self._conns: dict[str, set[PConn]] = {}

    # ------------------------------------------------------------------ registry
    def attach(self, c: PConn) -> None:
        with self._lock:
            self._conns.setdefault(c.pid, set()).add(c)

    def detach(self, c: PConn) -> None:
        with self._lock:
            s = self._conns.get(c.pid)
            if s is not None:
                s.discard(c)
                if not s:
                    self._conns.pop(c.pid, None)

    def conns(self, pid: str) -> list[PConn]:
        with self._lock:
            return list(self._conns.get(pid, ()))

    def connected(self, pid: str) -> set[str]:
        return {c.who.label for c in self.conns(pid) if c.who.is_device}

    def close_device(self, device_id: str) -> None:
        with self._lock:
            targets = [c for s in self._conns.values() for c in s if c.who.device_id == device_id]
        for c in targets:
            c.push({"type": "_close", "code": 4401})

    def close_playthrough(self, pid: str, code: int = 4410) -> None:
        for c in self.conns(pid):
            c.push({"type": "_close", "code": code})

    # ------------------------------------------------------------------ push (any thread)
    def snapshot_for(self, c: PConn, log: list[dict] | None = None) -> dict:
        info, state = self.plays.load(c.pid)
        version = self.plays.version_of(c.pid)
        return render(self.plays, c.who, info, state, version, log)

    def publish(self, pid: str, log: list[dict] | None = None, force: bool = False) -> None:
        conns = self.conns(pid)
        if not conns:
            return
        info, state = self.plays.load(pid)
        version = self.plays.version_of(pid)
        cache: dict[Any, dict] = {}
        for c in conns:
            if not force and info["revision"] <= c.last_revision:
                continue
            key = (c.who.kind, c.who.lan, c.who.device_id if c.who.kind != "pc" else None)
            msg = cache.get(key)
            if msg is None:
                msg = cache[key] = render(self.plays, c.who, info, state, version, log)
            c.last_revision = info["revision"]
            c.push(msg)

    def publish_all(self) -> None:
        """The computer's shared settings changed (display, language): every open game view is sent again."""
        with self._lock:
            pids = list(self._conns)
        for pid in pids:
            try:
                self.publish(pid, force=True)
            except Exception:      # one broken playthrough never stops the others from following
                continue

    def publish_lobby(self, pid: str) -> None:
        conns = self.conns(pid)
        if not conns:
            return
        online = self.connected(pid)
        for c in conns:
            lv = self.lobby_view(pid, c.who, online)
            if lv is not None:
                c.push({"type": "lobby", "lobby": lv})

    def revision(self, pid: str) -> int | None:
        from app.store.db import PlaythroughRow
        with self.plays.store.sm() as db:
            r = db.get(PlaythroughRow, pid)
            return None if r is None else r.revision
