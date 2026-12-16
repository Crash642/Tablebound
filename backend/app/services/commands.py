"""Validated, idempotent, revision-checked state changes.

Every trigger source (GM dashboard, GM remote, story engine; later players/AI) goes
through CommandService.apply — nothing writes to a renderer directly.

Guarantees (tested in tests/test_commands_reliability.py):
- one command = one SQLite transaction: snapshot, side tables (fog, dice, executions)
  and the command record commit together or not at all;
- a repeated command_id returns the stored result (incl. dice values) without
  re-applying and without re-emitting live events (no second animation);
- the same command_id with a different payload is refused (command_id_reused);
- expected_revision mismatch -> RevisionConflict (HTTP 409 + snapshot);
- the role comes from the server-side Principal, never from the payload.
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.domain import fog
from app.domain.dice import Rng
from app.domain.state import Scene, SessionState, snapshot_json
from app.services.hardware import Hardware
from app.storage.db import CommandRow, FogMaskRow, SessionRow, utcnow

Role = Literal["gm", "remote", "display", "player", "hero"]
FOG_HISTORY = 50


@dataclass(frozen=True)
class Principal:
    role: Role
    device_id: str | None = None
    # role "hero" only (follow-up E3): the seat the server bound the device to, never from a payload
    session_id: str | None = None
    hero_id: str | None = None
    host: bool = False

    @property
    def name(self) -> str:
        return self.role if self.device_id is None else f"{self.role}:{self.device_id}"


GM = Principal("gm")


class CommandIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")
    type: str = Field(max_length=64)
    expected_revision: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class CommandResult(BaseModel):
    command_id: str
    status: str  # committed | rejected
    revision: int
    error: dict[str, str] | None = None
    data: dict[str, Any] | None = None


class RevisionConflict(Exception):
    def __init__(self, state: SessionState):
        self.state = state


class SessionNotFound(Exception):
    pass


class Rejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class Live:
    """Ephemeral message sent once after commit (never part of snapshots or retries)."""

    audience: frozenset[str]
    msg: dict[str, Any]


@dataclass
class Ctx:
    db: Session
    session_id: str
    command_id: str
    principal: Principal
    rng: Rng
    hw: Hardware = field(default_factory=Hardware)
    data: dict[str, Any] = field(default_factory=dict)
    live: list[Live] = field(default_factory=list)
    # Run only after the transaction committed (in-memory server state, e.g. the active profile).
    on_commit: list[Callable[[], None]] = field(default_factory=list)

    # --- fog storage (versioned masks in map space) ---------------------------
    def fog_png(self, scene: Scene) -> bytes:
        row = self.db.get(FogMaskRow, (self.session_id, scene.id, scene.fog.version))
        if row is None:  # no mask yet: start fully hidden
            return fog.new_mask(scene.map_w_px, scene.map_h_px)
        return row.png

    def fog_commit(self, scene: Scene, png: bytes, opening: bool = False) -> None:
        """opening=True only for a change that can ONLY reveal (reveal brush/rect/region, reset to
        revealed); anything else counts as closing (Fog.closed_rev)."""
        last = self.db.scalar(select(func.max(FogMaskRow.version)).where(
            FogMaskRow.session_id == self.session_id, FogMaskRow.scene_id == scene.id)) or 0
        v = last + 1
        self.db.add(FogMaskRow(session_id=self.session_id, scene_id=scene.id, version=v, png=png))
        self.db.execute(delete(FogMaskRow).where(
            FogMaskRow.session_id == self.session_id, FogMaskRow.scene_id == scene.id,
            FogMaskRow.version <= v - FOG_HISTORY))
        scene.fog.version = v
        scene.fog.rev += 1
        if not opening:
            scene.fog.closed_rev = scene.fog.rev

    def fog_undo(self, scene: Scene) -> None:
        prev = self.db.scalar(select(func.max(FogMaskRow.version)).where(
            FogMaskRow.session_id == self.session_id, FogMaskRow.scene_id == scene.id,
            FogMaskRow.version < scene.fog.version))
        if prev is None:
            raise Rejected("nothing_to_undo", "Нечего отменять")
        self.db.execute(delete(FogMaskRow).where(
            FogMaskRow.session_id == self.session_id, FogMaskRow.scene_id == scene.id,
            FogMaskRow.version == scene.fog.version))
        scene.fog.version = prev
        scene.fog.rev += 1
        scene.fog.closed_rev = scene.fog.rev  # undoing a reveal hides

    def fog_drop_scene(self, scene_id: str) -> None:
        self.db.execute(delete(FogMaskRow).where(
            FogMaskRow.session_id == self.session_id, FogMaskRow.scene_id == scene_id))


Handler = Callable[[Ctx, SessionState, Any], None]


@dataclass(frozen=True)
class Spec:
    payload: type[BaseModel]
    fn: Handler
    roles: frozenset[str] = frozenset({"gm"})
    # The command must carry expected_revision: the state the player acted on (audit G1-04).
    observed: bool = False


def payload_hash(cmd: CommandIn) -> str:
    raw = json.dumps({"t": cmd.type, "p": cmd.payload}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def new_id() -> str:
    return uuid.uuid4().hex


class CommandService:
    def __init__(self, sm: sessionmaker[Session], handlers: dict[str, Spec], rng: Rng,
                 hw: Hardware | None = None):
        self._sm = sm
        self._handlers = handlers
        self.rng = rng
        self.hw = hw or Hardware()
        self._lock = threading.Lock()

    def _read(self, db: Session, row: SessionRow) -> SessionState:
        state = SessionState.model_validate_json(row.state_json)
        state.projection = self.hw.active(db)  # calibration is the room's, not the campaign's (G0.3)
        return state

    def load(self, session_id: str) -> SessionState:
        with self._sm() as db:
            row = db.get(SessionRow, session_id)
            if row is None:
                raise SessionNotFound(session_id)
            return self._read(db, row)

    def apply(self, session_id: str, cmd: CommandIn, principal: Principal
              ) -> tuple[CommandResult, SessionState, bool, list[Live]]:
        """Returns (result, current state, changed, live events). Raises RevisionConflict/SessionNotFound."""
        h = payload_hash(cmd)
        with self._lock, self._sm() as db:
            row = db.get(SessionRow, session_id)
            if row is None:
                raise SessionNotFound(session_id)
            state = self._read(db, row)

            prev = db.get(CommandRow, (session_id, cmd.command_id))
            if prev is not None:
                # A stored result is handed back only to the same principal for the same command
                # (audit А-05). Legacy rows without hash/initiator cannot be verified: never replayed.
                if prev.payload_hash != h or prev.initiator != principal.name:
                    return self._reject_unstored(cmd, state, "command_id_reused",
                                                 "Этот command_id уже использован"), state, False, []
                return CommandResult.model_validate_json(prev.result_json), state, False, []
            if cmd.expected_revision is not None and cmd.expected_revision != state.revision:
                raise RevisionConflict(state)

            new = state.model_copy(deep=True)
            ctx = Ctx(db=db, session_id=session_id, command_id=cmd.command_id, principal=principal, rng=self.rng,
                      hw=self.hw)
            try:
                spec = self._handlers.get(cmd.type)
                if spec is None:
                    raise Rejected("unknown_command", f"Неизвестная команда {cmd.type}")
                if principal.role not in spec.roles:
                    raise Rejected("forbidden", "Команда недоступна для этой роли")
                if spec.observed and cmd.expected_revision is None:
                    raise Rejected("revision_required", "Команда должна указывать версию состояния, которую видел игрок")
                try:
                    payload = spec.payload.model_validate(cmd.payload)
                except ValidationError as e:
                    err = e.errors()[0]
                    loc = ".".join(str(x) for x in err.get("loc", ()))
                    raise Rejected("invalid_payload", f"{loc}: {err.get('msg', 'invalid')}".strip(": ")) from e
                spec.fn(ctx, new, payload)
                new = SessionState.model_validate(new.model_dump())  # whole-state invariants
            except Rejected as r:
                db.rollback()  # discard side-table writes (fog, dice, executions) of this command
                result = CommandResult(command_id=cmd.command_id, status="rejected", revision=state.revision,
                                       error={"code": r.code, "message": r.message})
                self._record(db, session_id, cmd, h, principal, state.revision, result)
                db.commit()
                return result, state, False, []
            except ValidationError as e:  # handler produced an invalid state
                db.rollback()
                result = CommandResult(command_id=cmd.command_id, status="rejected", revision=state.revision,
                                       error={"code": "invalid_state", "message": str(e.errors()[0].get("msg"))})
                self._record(db, session_id, cmd, h, principal, state.revision, result)
                db.commit()
                return result, state, False, []

            new.revision = state.revision + 1
            row = db.get(SessionRow, session_id)
            row.revision = new.revision
            row.state_json = snapshot_json(new)
            result = CommandResult(command_id=cmd.command_id, status="committed", revision=new.revision,
                                   data=ctx.data or None)
            self._record(db, session_id, cmd, h, principal, new.revision, result)
            db.commit()
            for fn in ctx.on_commit:
                fn()
            return result, new, True, ctx.live

    @staticmethod
    def _reject_unstored(cmd: CommandIn, state: SessionState, code: str, msg: str) -> CommandResult:
        return CommandResult(command_id=cmd.command_id, status="rejected", revision=state.revision,
                             error={"code": code, "message": msg})

    @staticmethod
    def _record(db: Session, sid: str, cmd: CommandIn, h: str, p: Principal, rev: int, result: CommandResult) -> None:
        db.add(CommandRow(session_id=sid, command_id=cmd.command_id, type=cmd.type, revision=rev,
                          result_json=result.model_dump_json(), created_at=utcnow(), payload_hash=h,
                          initiator=p.name))


def dumps(obj: BaseModel) -> Any:
    return json.loads(obj.model_dump_json())
