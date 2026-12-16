"""Playthroughs (ADR-0012 level 4/5), the idempotent revisioned command wrapper and the single save.

Wrapper guarantees (modelled on app.services.commands, tested in tests/store):
- one command = one transaction: new state, revision and the command record commit together or not at all;
- same command_id + same payload from the same initiator -> the stored result, nothing re-applied;
- same command_id with a different payload (or from someone else) -> refused `command_id_reused`;
- expected_revision is required; a stale one -> StaleRevision carrying the current state, nothing applied;
- a rejected command changes nothing but is recorded, so its retry answers the same rejection.

Saves (master task §6.4): exactly one row per playthrough, written ONLY by save_and_finish, atomically in the
transaction that marks the playthrough finished; refused during a pending check / half a transition; a failed
write keeps the old save. The live state is never the resumable snapshot: commands and an exit without saving
leave the save untouched. resume() restores the save into the same playthrough (same heroes, same pinned
version) under a new revision. Test playthroughs are never saved and never listed.

The reducer is app.game.engine.apply (CORE agent). EngineReducer adapts it; until it exists commands answer 501.
Tests inject a fake reducer/initializer.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import uuid
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable, Protocol

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.store.db import (
    CampaignVersionRow, PlaythroughCommandRow, PlaythroughRow, PlaythroughSaveRow, Store, utcnow,
)
from app.store.errors import Conflict, Invalid, NotFound, StoreError
from app.store.gates import optional_attr, require

MODES = ("gm", "no_gm", "solo")


@dataclass(frozen=True)
class Actor:
    role: str                       # gm | player | remote | display (server-side principal, never payload)
    device_id: str | None = None

    @property
    def name(self) -> str:
        return self.role if self.device_id is None else f"{self.role}:{self.device_id}"


class PlayCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")
    type: str = Field(min_length=1, max_length=64)
    expected_revision: int = Field(ge=0)
    payload: dict[str, Any] = Field(default_factory=dict)


@dataclass
class Reduced:
    state: dict | None = None                     # None when rejected
    data: dict | None = None
    log: list[dict] = field(default_factory=list)
    rejected: tuple[str, str] | None = None


@dataclass(frozen=True)
class PlayCtx:
    playthrough_id: str
    command_id: str
    version: dict                                 # pinned CampaignVersion JSON
    test: bool


class Reducer(Protocol):
    def __call__(self, state: dict, cmd: PlayCommand, actor: Actor, ctx: PlayCtx) -> Reduced: ...


Initializer = Callable[[dict, dict, str, str, bool], dict]   # (version, setup, playthrough_id, mode, test) -> state


class StaleRevision(StoreError):
    status = 409

    def __init__(self, revision: int, state: dict, mode: str, test: bool) -> None:
        super().__init__("stale_revision", "Состояние уже изменилось — обновите и повторите", revision=revision)
        self.revision, self.state, self.mode, self.test = revision, state, mode, test
        self.view: dict | None = None   # the caller's role-filtered state, filled by the API layer


def payload_hash(cmd: PlayCommand) -> str:
    raw = json.dumps({"t": cmd.type, "p": cmd.payload}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _dump(x: Any) -> Any:
    if hasattr(x, "model_dump_json"):
        return json.loads(x.model_dump_json())
    return x


def _call_flex(fn: Callable, first: Any, avail: dict[str, Any]) -> Any:
    """Call fn(first, **only the keyword arguments its signature names)."""
    params = list(inspect.signature(fn).parameters.values())[1:]
    if any(p.kind is p.VAR_KEYWORD for p in params):
        return fn(first, **avail)
    return fn(first, **{p.name: avail[p.name] for p in params if p.name in avail})


@lru_cache(maxsize=32)
def _version_model(raw: str) -> Any:
    from app.game.world import CampaignVersion

    return CampaignVersion.model_validate_json(raw)


class EngineReducer:
    """Adapter to app.game.engine.apply(state: Playthrough, command, ...) (CORE agent's module).

    Keyword arguments are offered by name: command/cmd (dict {command_id,type,payload,actor}), actor,
    version/cv/campaign_version (CampaignVersion), catalog, ruleset, test. The result may be an object with
    `state` / `log` / `rejection` / `data`, a (state, log) tuple, or the new state; EngineReject -> rejection.
    """

    def __call__(self, state: dict, cmd: PlayCommand, actor: Actor, ctx: PlayCtx) -> Reduced:
        apply = require("app.game.engine", "apply", feature="игровые команды")
        model = require("app.game.state", "Playthrough", feature="игровые команды")
        reject_exc = optional_attr("app.game.state", "EngineReject") or ()
        cv = _version_model(json.dumps(ctx.version, sort_keys=True))
        from app.game import rules as rules_mod
        from app.game.catalog import Catalog

        c = {"command_id": cmd.command_id, "type": cmd.type, "payload": cmd.payload,
             "actor": {"role": actor.role, "device_id": actor.device_id}}
        avail = {"command": c, "cmd": c, "actor": c["actor"], "version": cv, "cv": cv, "campaign_version": cv,
                 "catalog": Catalog.model_validate({"defs": cv.defs}),
                 "ruleset": rules_mod.load(cv.ruleset), "test": ctx.test}
        try:
            res = _call_flex(apply, model.model_validate(state), avail)
        except reject_exc as e:  # type: ignore[misc]
            return Reduced(rejected=(getattr(e, "code", "rejected"), getattr(e, "message", str(e))))
        rej = getattr(res, "rejection", None)
        if rej is not None:
            return Reduced(rejected=(getattr(rej, "code", "rejected"), getattr(rej, "message", "")))
        if isinstance(res, tuple):
            new, log = res[0], res[1] if len(res) > 1 else []
            data = None
        elif hasattr(res, "state") and not hasattr(res, "characters"):
            new, log, data = res.state, getattr(res, "log", []), getattr(res, "data", None)
        else:
            new, log, data = res, [], None
        return Reduced(state=_dump(new), data=_dump(data) if data else None, log=[_dump(x) for x in log or []])


def engine_initializer(version: dict, setup: dict, pid: str, mode: str, test: bool) -> dict:
    fn = require("app.game.engine", "new_playthrough", "create_playthrough", "initial_state",
                 feature="создание прохождения")
    cv = _version_model(json.dumps(version, sort_keys=True))
    from app.game import rules as rules_mod

    avail = {"setup": setup, "playthrough_id": pid, "pid": pid, "id": pid, "mode": mode, "test": test,
             "ruleset": rules_mod.load(cv.ruleset)}
    return _dump(_call_flex(fn, cv, avail))


# ---------------------------------------------------------------- public summaries

def save_summary(state: dict, version: dict | None) -> dict:
    """Public card of a save: campaign name, hero names/classes, public progress. No secrets."""
    chars = state.get("characters") or {}
    heroes = []
    for hid in state.get("heroes") or []:
        ch = chars.get(hid) or {}
        heroes.append({"name": ch.get("name"), "class_id": ch.get("class_id"), "alive": ch.get("alive", True)})
    camp = (version or {}).get("campaign") or {}
    scenes = {s.get("id"): s.get("name") for s in camp.get("scenes", [])}
    visited = [sid for sid, s in (state.get("scenes") or {}).items() if isinstance(s, dict) and s.get("entered")]
    cur = state.get("scene")
    turn = state.get("turn") or {}
    return {"campaign_name": camp.get("name"), "heroes": heroes,
            "progress": {"scene": scenes.get(cur) if cur in visited else None, "scenes_visited": len(visited),
                         "round": turn.get("round"), "combat": bool(state.get("combat")),
                         "outcome": state.get("outcome")}}


def pending_reason(state: dict) -> str | None:
    if state.get("pending"):
        return "pending_check"
    pause = state.get("pause")
    if isinstance(pause, dict) and pause.get("kind") == "transition":
        return "transition_in_progress"
    return None


class Playthroughs:
    def __init__(self, store: Store, reducer: Reducer | None = None, initializer: Initializer | None = None) -> None:
        self.store = store
        self.reducer: Reducer = reducer or EngineReducer()
        self.initializer: Initializer = initializer or engine_initializer

    # ------------------------------------------------------------------ helpers
    def _row(self, db: Session, pid: str) -> PlaythroughRow:
        r = db.get(PlaythroughRow, pid)
        if r is None:
            raise NotFound("playthrough_not_found", "Прохождение не найдено", id=pid)
        return r

    def _version(self, db: Session, cid: str, v: int) -> dict:
        r = db.get(CampaignVersionRow, (cid, v))
        if r is None:
            raise NotFound("version_not_found", "Опубликованная версия не найдена", id=cid, version=v)
        return json.loads(r.data_json)

    @staticmethod
    def info(r: PlaythroughRow) -> dict:
        return {"id": r.id, "campaign_id": r.campaign_id, "campaign_version": r.campaign_version, "mode": r.mode,
                "test": bool(r.test), "revision": r.revision, "status": r.status, "created_at": r.created_at,
                "updated_at": r.updated_at}

    # ------------------------------------------------------------------ lifecycle
    def create(self, campaign_id: str, version: int, mode: str, *, test: bool = False,
               setup: dict | None = None) -> dict:
        if mode not in MODES:
            raise Invalid("bad_mode", "Неизвестный режим", mode=mode)
        with self.store.sm() as db:
            cv = self._version(db, campaign_id, version)
        allowed = ((cv.get("campaign") or {}).get("party") or {}).get("modes") or list(MODES)
        if not test and mode not in allowed:
            raise Invalid("mode_not_allowed", "Кампания не поддерживает этот режим", mode=mode)
        pid = uuid.uuid4().hex
        state = self.initializer(cv, setup or {}, pid, mode, test)
        if not isinstance(state, dict):
            raise Invalid("bad_initial_state", "Начальное состояние не создано")
        now = utcnow()
        with self.store.lock, self.store.sm() as db:
            r = PlaythroughRow(id=pid, campaign_id=campaign_id, campaign_version=version, mode=mode, test=int(test),
                               state_json=json.dumps(state, ensure_ascii=False), revision=0, status="active",
                               created_at=now, updated_at=now)
            db.add(r)
            db.commit()
            return self.info(r) | {"state": state}

    def load(self, pid: str) -> tuple[dict, dict]:
        """(info, full state) — callers filter by role before anything leaves the server."""
        with self.store.sm() as db:
            r = self._row(db, pid)
            return self.info(r), json.loads(r.state_json)

    def version_of(self, pid: str) -> dict:
        with self.store.sm() as db:
            r = self._row(db, pid)
            return self._version(db, r.campaign_id, r.campaign_version)

    def list(self, include_test: bool = False) -> list[dict]:
        st = select(PlaythroughRow).order_by(PlaythroughRow.updated_at.desc())
        if not include_test:
            st = st.where(PlaythroughRow.test == 0)
        with self.store.sm() as db:
            return [self.info(r) for r in db.scalars(st)]

    def discard_test(self, pid: str) -> None:
        """Leaving the editor test clears its state (master task §5.4). Only test playthroughs."""
        with self.store.lock, self.store.sm() as db:
            r = self._row(db, pid)
            if not r.test:
                raise Conflict("not_a_test", "Удалять можно только тестовое прохождение", id=pid)
            for c in db.scalars(select(PlaythroughCommandRow).where(PlaythroughCommandRow.playthrough_id == pid)):
                db.delete(c)
            db.delete(r)
            db.commit()

    # ------------------------------------------------------------------ commands
    def apply(self, pid: str, cmd: PlayCommand, actor: Actor) -> dict:
        h = payload_hash(cmd)
        with self.store.lock, self.store.sm() as db:
            r = self._row(db, pid)
            prev = db.get(PlaythroughCommandRow, (pid, cmd.command_id))
            if prev is not None:
                if prev.payload_hash != h or prev.initiator != actor.name:
                    return {"command_id": cmd.command_id, "status": "rejected", "revision": r.revision,
                            "error": {"code": "command_id_reused", "message": "Этот command_id уже использован"}}
                return json.loads(prev.result_json) | {"replayed": True}
            state = json.loads(r.state_json)
            if cmd.expected_revision != r.revision:
                raise StaleRevision(r.revision, state, r.mode, bool(r.test))
            if r.status != "active":
                result = {"command_id": cmd.command_id, "status": "rejected", "revision": r.revision,
                          "error": {"code": "playthrough_finished", "message": "Прохождение завершено"}}
                self._record(db, pid, cmd, h, actor, r.revision, result)
                db.commit()
                return result
            ctx = PlayCtx(playthrough_id=pid, command_id=cmd.command_id,
                          version=self._version(db, r.campaign_id, r.campaign_version), test=bool(r.test))
            out = self.reducer(json.loads(r.state_json), cmd, actor, ctx)   # gated errors propagate: nothing stored
            if out.rejected is not None or out.state is None:
                code, msg = out.rejected or ("rejected", "")
                result = {"command_id": cmd.command_id, "status": "rejected", "revision": r.revision,
                          "error": {"code": code, "message": msg}}
                self._record(db, pid, cmd, h, actor, r.revision, result)
                db.commit()
                return result
            r.revision += 1
            r.state_json = json.dumps(out.state, ensure_ascii=False)
            r.updated_at = utcnow()
            result = {"command_id": cmd.command_id, "status": "committed", "revision": r.revision,
                      "data": out.data, "log": out.log}
            self._record(db, pid, cmd, h, actor, r.revision, result)
            db.commit()
            return result

    @staticmethod
    def _record(db: Session, pid: str, cmd: PlayCommand, h: str, actor: Actor, rev: int, result: dict) -> None:
        db.add(PlaythroughCommandRow(playthrough_id=pid, command_id=cmd.command_id, type=cmd.type, payload_hash=h,
                                     initiator=actor.name, revision=rev,
                                     result_json=json.dumps(result, ensure_ascii=False), created_at=utcnow()))

    # ------------------------------------------------------------------ save / resume
    def save_and_finish(self, pid: str, expected_revision: int | None = None) -> dict:
        with self.store.lock, self.store.sm() as db:
            r = self._row(db, pid)
            if r.test:
                raise Conflict("test_not_saved", "Тестовое прохождение не сохраняется", id=pid)
            if r.status != "active":
                raise Conflict("already_finished", "Прохождение уже завершено", id=pid)
            if expected_revision is not None and expected_revision != r.revision:
                raise StaleRevision(r.revision, json.loads(r.state_json), r.mode, bool(r.test))
            state = json.loads(r.state_json)
            reason = pending_reason(state)
            if reason:
                msg = {"pending_check": "Сначала завершите незаконченную проверку",
                       "transition_in_progress": "Сначала завершите переход"}[reason]
                raise Conflict(reason, msg, id=pid)
            summary = save_summary(state, self._version(db, r.campaign_id, r.campaign_version))
            now = utcnow()
            save = db.get(PlaythroughSaveRow, pid)
            if save is None:
                save = PlaythroughSaveRow(playthrough_id=pid)
                db.add(save)
            save.campaign_id, save.campaign_version = r.campaign_id, r.campaign_version
            save.revision, save.state_json = r.revision, r.state_json
            save.summary_json, save.saved_at = json.dumps(summary, ensure_ascii=False), now
            r.status, r.updated_at = "finished", now
            db.commit()   # one transaction: a failure leaves the old save and the active playthrough
            return {"playthrough_id": pid, "revision": r.revision, "saved_at": now, "summary": summary}

    def get_save(self, pid: str) -> dict | None:
        with self.store.sm() as db:
            s = db.get(PlaythroughSaveRow, pid)
            if s is None:
                return None
            return {"playthrough_id": pid, "revision": s.revision, "saved_at": s.saved_at,
                    "summary": json.loads(s.summary_json), "state": json.loads(s.state_json)}

    def list_saves(self) -> list[dict]:
        """One entry per (non-test) playthrough that has a save; public data only."""
        with self.store.sm() as db:
            rows = db.execute(select(PlaythroughSaveRow, PlaythroughRow)
                              .join(PlaythroughRow, PlaythroughRow.id == PlaythroughSaveRow.playthrough_id)
                              .where(PlaythroughRow.test == 0)
                              .order_by(PlaythroughSaveRow.saved_at.desc())).all()
            return [{"playthrough_id": s.playthrough_id, "campaign_id": s.campaign_id,
                     "campaign_version": s.campaign_version, "mode": p.mode, "saved_at": s.saved_at,
                     "status": p.status, "unsaved_progress": p.status == "active" and p.revision != s.revision,
                     **json.loads(s.summary_json)} for s, p in rows]

    def resume(self, pid: str, *, discard_unsaved: bool = False) -> dict:
        """Continue the same playthrough from its save: same heroes, same pinned version, new revision."""
        with self.store.lock, self.store.sm() as db:
            r = self._row(db, pid)
            s = db.get(PlaythroughSaveRow, pid)
            if r.test or s is None:
                raise NotFound("no_save", "У этого прохождения нет сохранения", id=pid)
            if r.status == "active" and r.revision != s.revision and not discard_unsaved:
                raise Conflict("unsaved_progress", "Есть несохранённый прогресс; он будет потерян при продолжении "
                                                   "с сохранения", id=pid)
            r.state_json = s.state_json
            r.revision = max(r.revision, s.revision) + 1   # clients holding older revisions are refused
            r.status, r.updated_at = "active", utcnow()
            db.commit()
            return self.info(r) | {"state": json.loads(r.state_json)}
