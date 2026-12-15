"""Validated, idempotent, revision-checked state changes.

Every trigger source (GM dashboard now; remote/story engine later) goes through
CommandService.apply — nothing writes to the renderer directly.
"""

from __future__ import annotations

import json
import threading
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.domain.geometry import QuadError, projection_matrix
from app.domain.state import Grid, MapPlacement, ProjectionProfile, SessionState
from app.storage.db import CommandRow, SessionRow, utcnow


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


class RevisionConflict(Exception):
    def __init__(self, state: SessionState):
        self.state = state


class Rejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FlagPayload(_P):
    on: bool


class SceneRef(_P):
    scene_id: str


class SceneUpdate(_P):
    scene_id: str
    grid: Grid | None = None
    placement: MapPlacement | None = None


def _projection_set(s: SessionState, p: ProjectionProfile) -> None:
    try:
        projection_matrix(p.table_w_mm, p.table_h_mm, p.output_w_px, p.output_h_px,
                          [(c.x, c.y) for c in p.corners_px])
    except QuadError as e:
        raise Rejected(f"quad_{e.code}", "Неверные углы калибровки; сохранённый профиль не изменён") from e
    s.projection = p


def _scene(s: SessionState, scene_id: str):
    sc = s.scenes.get(scene_id)
    if sc is None:
        raise Rejected("unknown_scene", "Сцена не найдена")
    return sc


def _scene_update(s: SessionState, p: SceneUpdate) -> None:
    sc = _scene(s, p.scene_id)
    if p.grid is not None:
        sc.grid = p.grid
    if p.placement is not None:
        sc.placement = p.placement


def _scene_publish(s: SessionState, p: SceneRef) -> None:
    _scene(s, p.scene_id)
    s.published_scene_id = p.scene_id  # blackout is NOT lifted implicitly


def _scene_select(s: SessionState, p: SceneRef) -> None:
    _scene(s, p.scene_id)
    s.working_scene_id = p.scene_id  # does not change what the display shows


def _set_blackout(s: SessionState, p: FlagPayload) -> None:
    s.blackout = p.on


def _set_test_pattern(s: SessionState, p: FlagPayload) -> None:
    s.test_pattern = p.on


HANDLERS: dict[str, tuple[type[BaseModel], Callable[[SessionState, Any], None]]] = {
    "projection.set": (ProjectionProfile, _projection_set),
    "blackout.set": (FlagPayload, _set_blackout),
    "test_pattern.set": (FlagPayload, _set_test_pattern),
    "scene.update": (SceneUpdate, _scene_update),
    "scene.publish": (SceneRef, _scene_publish),
    "scene.select_working": (SceneRef, _scene_select),
}


class CommandService:
    def __init__(self, sm: sessionmaker[Session], initial: Callable[[], SessionState]):
        self._sm = sm
        self._initial = initial
        self._lock = threading.Lock()

    def load(self, session_id: str) -> SessionState:
        with self._sm() as db:
            row = db.get(SessionRow, session_id)
            if row is None:
                state = self._initial()
                db.add(SessionRow(id=session_id, revision=state.revision, state_json=state.model_dump_json()))
                db.commit()
                return state
            return SessionState.model_validate_json(row.state_json)

    def apply(self, session_id: str, cmd: CommandIn) -> tuple[CommandResult, SessionState, bool]:
        """Returns (result, current state, changed). Raises RevisionConflict."""
        self.load(session_id)  # ensure the session row exists
        with self._lock, self._sm() as db:
            prev = db.get(CommandRow, (session_id, cmd.command_id))
            row = db.get(SessionRow, session_id)
            state = SessionState.model_validate_json(row.state_json)
            if prev is not None:  # retry: same answer, no second application
                return CommandResult.model_validate_json(prev.result_json), state, False
            if cmd.expected_revision is not None and cmd.expected_revision != state.revision:
                raise RevisionConflict(state)

            new = state.model_copy(deep=True)
            try:
                if cmd.type not in HANDLERS:
                    raise Rejected("unknown_command", f"Неизвестная команда {cmd.type}")
                model, fn = HANDLERS[cmd.type]
                try:
                    payload = model.model_validate(cmd.payload)
                except ValidationError as e:
                    raise Rejected("invalid_payload", str(e.errors()[0].get("msg", "invalid"))) from e
                fn(new, payload)
                SessionState.model_validate(new.model_dump())  # whole-state invariant check
            except Rejected as r:
                result = CommandResult(command_id=cmd.command_id, status="rejected", revision=state.revision,
                                       error={"code": r.code, "message": r.message})
                db.add(CommandRow(session_id=session_id, command_id=cmd.command_id, type=cmd.type,
                                  revision=state.revision, result_json=result.model_dump_json(), created_at=utcnow()))
                db.commit()
                return result, state, False

            new.revision = state.revision + 1
            row.revision = new.revision
            row.state_json = new.model_dump_json()
            result = CommandResult(command_id=cmd.command_id, status="committed", revision=new.revision)
            db.add(CommandRow(session_id=session_id, command_id=cmd.command_id, type=cmd.type,
                              revision=new.revision, result_json=result.model_dump_json(), created_at=utcnow()))
            db.commit()  # state + command record in one transaction
            return result, new, True


def dumps(obj: BaseModel) -> Any:
    return json.loads(obj.model_dump_json())
