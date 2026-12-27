"""Who is calling the play API, and what the engine may let them do (ADR-0013, master task §2.2).

Principals (derived from the connection, NEVER from a request body):
  pc         the computer itself (loopback, no token): GM in a GM-mode playthrough, host in no_gm, the
             player of every hero in solo, the author in an editor test
  display    loopback screen / projector (WS only, ``as=display``): public table view only
  hero       a paired phone bound to ONE playthrough and, after its claim, to ONE seat (= one hero)
  gm_remote  a paired GM remote phone (GM-mode playthroughs only): public view + a short command whitelist
Hero / gm_remote tokens live in the play tables (app.play.db), are stored as sha256 only and are accepted on
the loopback listener and the LAN listener alike; on the LAN listener nothing else is accepted.

``PlayEngine`` maps a principal to the engine ``Actor`` and enforces the command policy inside the reducer,
so every path through it (REST, WS, retries) applies the same rules:
  * gm_remote -> engine ``gm`` only in a GM-mode, non-test playthrough and only for GM_REMOTE_COMMANDS
    (``ack`` only as the GM, i.e. without ``hero``); never debug, start, enemy moves or hero commands;
  * hero device -> engine ``player`` of the heroes it controls; never GM/debug/start commands;
  * a physical ``roll`` is accepted only from the seat owner of that hero (``pc`` for PC heroes), so even the
    GM cannot type the faces of a phone hero.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from fastapi import Request
from sqlalchemy import select, update

from app.play.db import DeviceRow, InviteRow, LobbyRow, SeatRow
from app.services.lan import is_lan
from app.store.db import Store, utcnow
from app.store.playthroughs import Actor, EngineAdapter, PlayCommand, PlayCtx, Reduced, controlled_heroes

PAIR_TTL = 600
# A short PIN typed by hand on a hero phone, next to the QR's one-time code (never instead of it): six digits, five
# minutes, one use, hero invitations only (never a GM remote). Five wrong PINs within ten minutes void every PIN in
# play — a guesser gets at most five tries per issued PIN (p <= 5e-6) — the QR and the long code keep working.
PIN_TTL = 300
PIN_FAILS = 5
PIN_FAIL_WINDOW = 600
PLAY_ROLES = ("hero", "gm_remote")
GM_REMOTE_COMMANDS = frozenset({"gm_trigger_event", "gm_fire_trigger", "ack", "narrative_skip_wait",
                                "gm_set_enemy_control"})
HERO_DENIED = frozenset({"start", "enemy_act", "gm_set_enemy_control", "narrative_skip_wait", "dialogue_skip_wait"})


def _h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


@dataclass(frozen=True)
class PlayPrincipal:
    kind: str                                  # pc | display | hero | gm_remote
    lan: bool = False
    device_id: str | None = None
    playthrough_id: str | None = None          # devices are bound to one playthrough
    seat_id: str | None = None                 # hero devices: the claimed seat (= engine hero id)

    @property
    def label(self) -> str:
        """Seat owner / hero controller label."""
        return "pc" if self.kind == "pc" else f"device:{self.device_id}"

    @property
    def is_device(self) -> bool:
        return self.kind in PLAY_ROLES

    def store_actor(self) -> Actor:
        if self.kind == "pc":
            return Actor("gm")                 # the store's 'gm' = this computer (mode decides GM/host/solo)
        if self.kind == "display":
            return Actor("display")
        return Actor(self.kind, self.device_id)


class Pairing:
    """One-time invitation codes -> device tokens bound to one playthrough (and later one seat)."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self._pins: dict[str, tuple[str, float]] = {}    # pin -> (one-time code, monotonic expiry); memory only
        self._pin_fails: list[float] = []
        self._pin_lock = threading.Lock()

    def issue_pin(self, code: str) -> str:
        """A six-digit PIN for an existing hero invitation code (unique among the PINs in play)."""
        now = time.monotonic()
        with self._pin_lock:
            self._pins = {p: v for p, v in self._pins.items() if v[1] > now}
            while True:
                pin = f"{secrets.randbelow(10 ** 6):06d}"
                if pin not in self._pins:
                    break
            self._pins[pin] = (code, now + PIN_TTL)
        return pin

    def pair_pin(self, pin: str, name: str) -> dict | None:
        """One use: the PIN is taken out before its code is consumed (the code's own atomic UPDATE then decides).
        A wrong PIN counts against every PIN in play; too many void them all."""
        now = time.monotonic()
        with self._pin_lock:
            self._pin_fails = [f for f in self._pin_fails if now - f < PIN_FAIL_WINDOW]
            hit = self._pins.pop(pin, None)
            if hit is None or hit[1] <= now:
                self._pin_fails.append(now)
                if len(self._pin_fails) >= PIN_FAILS:
                    self._pins.clear()
                    self._pin_fails.clear()
                return None
        return self.pair(hit[0], name)

    def create_invite(self, pid: str, role: str) -> tuple[str, str]:
        if role not in PLAY_ROLES:
            raise ValueError(role)
        code = secrets.token_urlsafe(16)
        expires = (datetime.now(timezone.utc) + timedelta(seconds=PAIR_TTL)).isoformat(timespec="seconds")
        with self.store.lock, self.store.sm() as db:
            db.add(InviteRow(code_hash=_h(code), playthrough_id=pid, role=role, expires_at=expires, used=0))
            db.commit()
        return code, expires

    def pair(self, code: str, name: str) -> dict | None:
        """The code is consumed by one conditional UPDATE; the device is created in the same transaction."""
        h = _h(code)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.store.lock, self.store.sm() as db:
            res = db.execute(update(InviteRow)
                             .where(InviteRow.code_hash == h, InviteRow.used == 0, InviteRow.expires_at >= now)
                             .values(used=1))
            if res.rowcount != 1:
                db.rollback()
                return None
            inv = db.get(InviteRow, h)
            token = secrets.token_urlsafe(32)
            device_id = secrets.token_hex(6)
            db.add(DeviceRow(id=device_id, playthrough_id=inv.playthrough_id, role=inv.role,
                             name=(name.strip() or "Телефон")[:60], token_hash=_h(token), created_at=utcnow(),
                             revoked=0))
            db.commit()
            return {"device_id": device_id, "token": token, "playthrough_id": inv.playthrough_id, "role": inv.role}

    def resolve(self, token: str | None, lan: bool) -> PlayPrincipal | None:
        """Read-only (no last-seen write: heartbeats and reconnects never write to the database)."""
        if not token or len(token) > 200:
            return None
        with self.store.sm() as db:
            row = db.scalar(select(DeviceRow).where(DeviceRow.token_hash == _h(token)))
            if row is None or row.revoked:
                return None
            return PlayPrincipal(row.role, lan, row.id, row.playthrough_id, row.seat_id)

    def is_active(self, device_id: str | None) -> bool:
        if device_id is None:
            return True
        with self.store.sm() as db:
            row = db.get(DeviceRow, device_id)
            return row is not None and not row.revoked

    def devices(self, pid: str) -> list[dict]:
        with self.store.sm() as db:
            return [{"id": d.id, "name": d.name, "role": d.role, "seat_id": d.seat_id, "created_at": d.created_at,
                     "revoked": bool(d.revoked)}
                    for d in db.scalars(select(DeviceRow).where(DeviceRow.playthrough_id == pid)
                                        .order_by(DeviceRow.created_at))]

    def revoke(self, pid: str, device_id: str) -> bool:
        """Revoke a device. In a running game its heroes pass to this computer (controller ``pc``): a lost or broken
        phone must not lock the table — with a physical check open, nobody else could enter the faces, a new phone
        could not take the seat and the game could not be saved (audit C-SRV-01). The computer plays the hero (or
        enters its dice) and, after a save, may hand the heroes to phones again (switch_control).

        The same holds for the SAVE and for a game that is not running: otherwise «continue» brings the revoked phone
        back as the controller and nobody can move its hero. A seat it held in an open / hand-over lobby is free again."""
        import json

        from app.store.db import PlaythroughRow, PlaythroughSaveRow
        with self.store.lock, self.store.sm() as db:
            row = db.get(DeviceRow, device_id)
            if row is None or row.playthrough_id != pid:
                return False
            row.revoked, row.seat_id = 1, None
            lobby = db.get(LobbyRow, pid)
            for seat in db.scalars(select(SeatRow).where(SeatRow.playthrough_id == pid,
                                                         SeatRow.owner == f"device:{device_id}")):
                if lobby is not None and lobby.status in ("open", "handover"):
                    seat.owner, seat.ready = None, 0
                    if lobby.status == "open":
                        seat.hero_json, seat.class_id = None, None     # as Lobby.release: the class slot is free
                    lobby.revision += 1
                else:
                    seat.owner, seat.ready = "pc", 1
            pr = db.get(PlaythroughRow, pid)
            for holder in (pr, db.get(PlaythroughSaveRow, pid)):
                if holder is None:
                    continue
                st = json.loads(holder.state_json)
                mine = controlled_heroes(st, device_id)
                if not mine:
                    continue
                for h in mine:
                    st["characters"][h]["controller"] = "pc"
                holder.state_json = json.dumps(st, ensure_ascii=False)
                if holder is pr:
                    pr.revision += 1           # clients holding the old control are refused and reload
            db.commit()
            return True


def resolver(pairing: Pairing, base: Callable[[Request], Any]) -> Callable[[Request], PlayPrincipal | None]:
    """HTTP principal: a bearer token -> its device; otherwise only a loopback GM principal (from main.py's
    resolver) becomes ``pc``. A LAN request without a valid play token is anonymous (None)."""

    def resolve(request: Request) -> PlayPrincipal | None:
        lan = is_lan(request.scope)
        h = request.headers.get("authorization", "")
        if h.lower().startswith("bearer "):
            return pairing.resolve(h[7:].strip(), lan)
        if lan:
            return None
        p = base(request)
        if p is not None and getattr(p, "role", None) == "gm" and getattr(p, "device_id", None) is None:
            return PlayPrincipal("pc", False)
        return None

    return resolve


HERO_ID_KEYS = ("hero",)


def command_policy(actor: Actor, cmd_type: str, payload: dict, mode: str, test: bool,
                   state: dict | None = None) -> tuple[str, str] | None:
    """(code, message) when the principal may never send this command; None = let the engine decide."""
    if actor.role == "display":
        return "forbidden", "Экран не отправляет команды"
    for key in HERO_ID_KEYS:          # ids are compared / looked up below: a list or object is malformed input
        if key in payload and payload[key] is not None and not isinstance(payload[key], str):
            return "invalid_command", f"Поле {key} должно быть строкой-идентификатором героя"
    if actor.role == "gm_remote":
        if mode != "gm" or test:
            return "forbidden", "Пульт ведущего работает только в игре с ведущим"
        if cmd_type not in GM_REMOTE_COMMANDS or cmd_type.startswith("debug_"):
            return "forbidden", "Эта команда недоступна пульту ведущего"
        if cmd_type == "ack" and payload.get("hero") is not None:
            return "forbidden", "Пульт подтверждает только как ведущий"
        return None
    if actor.role == "hero":
        if cmd_type in HERO_DENIED or cmd_type.startswith(("gm_", "debug_")):
            return "forbidden", "Эта команда недоступна устройству героя"
        if state is not None:
            mine = set(controlled_heroes(state, actor.device_id))
            for key in HERO_ID_KEYS:
                if key in payload and payload[key] is not None and payload[key] not in mine:
                    return "forbidden", "Это устройство управляет только своим героем"
    if cmd_type == "roll" and state is not None:
        hero = (state.get("characters") or {}).get(payload.get("hero") or "") or {}
        if actor.role == "gm" and actor.device_id is None:
            allowed: set[Any] = {"pc", None}
        else:
            allowed = {actor.device_id, f"device:{actor.device_id}"}
        if hero and hero.get("controller") not in allowed:
            return "forbidden", "Физический результат вводит только владелец героя"
    return None


class PlayEngine(EngineAdapter):
    """EngineAdapter with the play roles (gm_remote, hero) and the command policy above.
    ``online``: the devices of a playthrough that are connected now (``PlayHub.connected``) — the game itself does not
    know whether a phone is there."""

    def __init__(self, installers: tuple | None = None) -> None:
        super().__init__(installers)
        self.online: Callable[[str], set[str]] = lambda pid: set()

    @staticmethod
    def engine_actor(actor: Actor, mode: str, test: bool, state: dict, payload: dict | None = None) -> Any:
        if actor.role == "gm_remote":
            from app.game.engine import Actor as EActor
            if mode == "gm" and not test:
                return EActor("gm")
            return EActor("player", frozenset())
        if actor.role == "display":
            from app.game.engine import Actor as EActor
            return EActor("player", frozenset())
        return EngineAdapter.engine_actor(actor, mode, test, state, payload)

    def reduce(self, state: dict, cmd: PlayCommand, actor: Actor, ctx: PlayCtx) -> Reduced:
        refused = command_policy(actor, cmd.type, cmd.payload, ctx.mode, ctx.test, state)
        if refused is not None:
            return Reduced(rejected=refused)
        if cmd.type == "dialogue_skip_wait":        # judged now, not when the question was shown: the phone may be back
            hero = (state.get("characters") or {}).get(str(cmd.payload.get("hero") or "")) or {}
            if hero.get("controller") in self.online(ctx.playthrough_id):
                return Reduced(rejected=("hero_back", "the phone of this hero is connected again"))
        return super().reduce(state, cmd, actor, ctx)
