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

The reducer is app.game.engine.apply; EngineAdapter binds it (plus new_playthrough and the role views). Tests
inject a fake reducer / initializer / viewer.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.store.db import (
    CampaignVersionRow, PlaythroughCommandRow, PlaythroughRow, PlaythroughSaveRow, Store, utcnow,
)
from app.game import engine as game_engine
from app.game import soundpack, stage
from app.game import views as game_views
from app.game.dice import new_seed
from app.game.state import Playthrough
from app.game.world import CampaignVersion
from app.game.world_systems import install_all
from app.store.errors import Conflict, Invalid, NotFound, StoreError

MODES = ("gm", "no_gm", "solo")


@dataclass(frozen=True)
class Actor:
    role: str                       # gm | player | remote | display (server-side principal, never payload)
    device_id: str | None = None

    @property
    def name(self) -> str:
        return self.role if self.device_id is None else f"{self.role}:{self.device_id}"


# campaign ids of editor-test versions: app.store.campaigns.TEST_VERSION_PREFIX — the hidden stored versions of the
# one editor-test path (app.play.testplay, Q21). "~test~" was the retired in-memory variant: still refused for a
# normal playthrough. Only test playthroughs may use them.
EDITOR_TEST_PREFIXES = ("__test__.", "~test~")
# Q20: the idempotency registry keeps the tail of the last COMMAND_TAIL revisions. A late duplicate of an older
# committed command can never apply twice: it carries its old expected_revision and is refused as stale. A rejected
# command changed nothing, so its late duplicate is judged again on unchanged rules/state. Pruning runs at a
# committed command every COMMAND_PRUNE_EVERY revisions (inside the same transaction) and at save.
COMMAND_TAIL = 256
COMMAND_PRUNE_EVERY = 64
# C-SRV-05: refusals do not move the revision, so the tail above never trims them. At most REJECTED_TAIL refusals
# are kept per revision (the newest); an older trimmed refusal sent again is simply judged again on the same state.
# A command's payload is bounded too (the reducer parses it under the store lock).
REJECTED_TAIL = 64
PAYLOAD_MAX_BYTES = 64 * 1024


class PlayCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")
    type: str = Field(min_length=1, max_length=64)
    expected_revision: int = Field(ge=0)
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("payload")
    @classmethod
    def _bounded(cls, v: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(v, ensure_ascii=False, default=str).encode()) > PAYLOAD_MAX_BYTES:
            raise ValueError(f"payload is larger than {PAYLOAD_MAX_BYTES} bytes")
        return v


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
    mode: str = "gm"


class Reducer(Protocol):
    def __call__(self, state: dict, cmd: PlayCommand, actor: Actor, ctx: PlayCtx) -> Reduced: ...


Initializer = Callable[[dict, dict, str, str, bool], dict]   # (version, setup, playthrough_id, mode, test) -> state


@dataclass(frozen=True)
class Audience:
    """Who a state is rendered for: the GM (GM mode / editor test), the shared table, or specific heroes."""
    kind: str                       # gm | public | heroes
    heroes: tuple[str, ...] = ()


Viewer = Callable[[dict, dict, Audience], dict]               # (state, version, audience) -> JSON view


def _pc_heroes(state: dict) -> frozenset[str]:
    """Heroes of a phone game that this computer controls (controller ``pc``)."""
    chars = state.get("characters") or {}
    return frozenset(h for h in state.get("heroes") or [] if (chars.get(h) or {}).get("controller") == "pc")


def _concerns(state: dict, payload: dict, heroes: frozenset[str]) -> bool:
    """The command acts for one of ``heroes``: names it, or answers its open conversation."""
    if payload.get("hero") in heroes:
        return True
    active = ((state.get("world") or {}).get("dialogue") or {}).get("active") or {}
    return bool(payload.get("session")) and active.get("id") == payload.get("session") and active.get("hero") in heroes


def controlled_heroes(state: dict, device_id: str | None) -> tuple[str, ...]:
    """Heroes whose lobby controller is this paired device (Character.controller = device id or 'device:<id>')."""
    if not device_id:
        return ()
    chars = state.get("characters") or {}
    mine = {device_id, f"device:{device_id}"}
    return tuple(h for h in state.get("heroes") or [] if (chars.get(h) or {}).get("controller") in mine)


def audience_for(actor: Actor, lan: bool, mode: str, test: bool, state: dict) -> Audience:
    """Privacy decision (master task §2.2). Only the GM on this computer in a GM-mode playthrough (or the
    author of an editor test) gets the GM view. A no-GM host gets the table view, a solo PC its own heroes.
    Every paired device - including today's `remote` pairing - is treated as a player: only the heroes it
    controls, never the GM view (a dedicated GM-remote role does not exist in rules v2 yet)."""
    if actor.role == "gm" and not lan:
        if test or mode == "gm":
            return Audience("gm")
        if mode == "solo":
            return Audience("heroes", tuple(state.get("heroes") or ()))
        return Audience("public")
    heroes = controlled_heroes(state, actor.device_id)
    return Audience("heroes", heroes) if heroes else Audience("public")


def _viewers(audience: Audience) -> list[str]:
    if audience.kind == "gm":
        return ["gm"]
    return [f"hero:{h}" for h in audience.heroes] if audience.heroes else ["public"]


def visible_log(log: list[dict], audience: Audience) -> list[dict]:
    from app.game.engine import log_visible_any
    viewers = _viewers(audience)
    return [e for e in log if log_visible_any((e or {}).get("audience", "all"), viewers)]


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
    if hasattr(x, "model_dump"):
        return x.model_dump(mode="json")
    return x


class EngineAdapter:
    """Binds the store to the pure engine (app.game.engine / state / views).

    reducer:     engine.apply(Playthrough, command dict, EngineContext) -> Outcome(state, logs, rejection)
    initializer: engine.new_playthrough(ctx, playthrough_id, mode, seed, test) -> lobby Playthrough
                 (heroes join with the engine's `start` command, not here); editor tests use engine mode "test"
    viewer:      views.gm_view / public_view / hero_view (the GM view never carries the RNG seed)
    The server principal becomes an engine Actor here (never from the payload).
    """

    def __init__(self, installers: tuple | None = None) -> None:
        # WORLD hook installers (events/quests/dialogue), passed to build_context; every route through the store
        # uses the same world rules
        self.installers = (install_all,) if installers is None else installers
        self._ctx: dict[str, Any] = {}

    def _context(self, version: dict) -> Any:
        key = f"{version.get('campaign_id')}@{version.get('version')}:{version.get('content_hash')}"
        ctx = self._ctx.get(key)
        if ctx is None:
            ctx = game_engine.build_context(CampaignVersion.model_validate(version), game_engine.Actor("system"),
                                            installers=self.installers)
            if len(self._ctx) > 32:
                self._ctx.clear()
            self._ctx[key] = ctx
        return ctx

    @staticmethod
    def engine_actor(actor: Actor, mode: str, test: bool, state: dict, payload: dict | None = None) -> Any:
        engine_actor = game_engine.Actor
        if actor.role == "gm" and actor.device_id is None:
            if test or mode == "gm":
                return engine_actor("gm")
            if mode == "solo":
                return engine_actor("player", frozenset(state.get("heroes") or ()))
            mine = _pc_heroes(state)
            if mine and _concerns(state, payload or {}, mine):
                # a hero handed to this computer (its phone was revoked mid-game, audit C-SRV-01): the computer
                # plays that hero like its phone did; every other command stays the host's
                return engine_actor("player", mine)
            return engine_actor("host")
        return engine_actor("player", frozenset(controlled_heroes(state, actor.device_id)))

    def reduce(self, state: dict, cmd: "PlayCommand", actor: Actor, ctx: PlayCtx) -> Reduced:
        ectx = self._context(ctx.version).as_actor(self.engine_actor(actor, ctx.mode, ctx.test, state, cmd.payload),
                                                   hashlib.sha256(f"{ctx.playthrough_id}/{ctx.command_id}".encode()).hexdigest()[:8])
        out = game_engine.apply(Playthrough.model_validate(state), {"type": cmd.type, **cmd.payload}, ectx)
        if out.rejection is not None:
            return Reduced(rejected=(out.rejection.code, out.rejection.message))
        return Reduced(state=_dump(out.state), log=[_dump(x) for x in out.logs])

    def init(self, version: dict, setup: dict, pid: str, mode: str, test: bool) -> dict:
        return _dump(game_engine.new_playthrough(self._context(version), pid, "test" if test else mode, new_seed(), test))

    def settle(self, state: dict, version: dict) -> dict:
        """What must be put right when a game is continued (the state itself when there is nothing)."""
        talk = ((state.get("world") or {}).get("dialogue") or {}).get("active")
        if not talk or ((state.get("characters") or {}).get(talk.get("hero")) or {}).get("alive", True):
            return state
        return _dump(game_engine.settle_fallen_talk(Playthrough.model_validate(state), self._context(version)))

    def view(self, state: dict, version: dict, audience: Audience) -> dict:
        pt = Playthrough.model_validate(state)
        ectx = self._context(version)
        if audience.kind == "gm":
            return game_views.gm_view(pt, ectx)
        if audience.kind == "heroes" and len(audience.heroes) == 1:
            return game_views.hero_view(pt, ectx, audience.heroes[0])
        if audience.kind == "heroes" and audience.heroes:
            # A device controlling several heroes (solo PC, shared phone): the hero view of the first one with
            # legal_moves_by_hero for all of them, plus every controlled hero's private card under "mine".
            out = game_views.hero_view(pt, ectx, audience.heroes[0], controlled=audience.heroes)
            out["mine"] = {h: game_views.hero_view(pt, ectx, h, controlled=[h])["me"] for h in audience.heroes}
            return out
        return game_views.public_view(pt, ectx)


# ---------------------------------------------------------------- public summaries

def save_summary(state: dict, version: dict | None) -> dict:
    """Public card of a save: campaign name, hero names/classes, public progress. No secrets."""
    chars = state.get("characters") or {}
    defs = (version or {}).get("defs") or {}
    heroes = []
    for hid in state.get("heroes") or []:
        ch = chars.get(hid) or {}
        cdef = defs.get(ch.get("class_id")) or {}
        heroes.append({"name": ch.get("name"), "class_id": ch.get("class_id"), "alive": ch.get("alive", True),
                       # UX: the menu card shows the class by its pinned name, never a raw id
                       "class_name": cdef.get("name") if cdef.get("kind") == "class" else None})
    camp = (version or {}).get("campaign") or {}
    scenes = {s.get("id"): s.get("name") for s in camp.get("scenes", [])}
    visited = [sid for sid, s in (state.get("scenes") or {}).items() if isinstance(s, dict) and s.get("entered")]
    cur = state.get("scene")
    turn = state.get("turn") or {}
    return {"campaign_name": camp.get("name"), "heroes": heroes,
            "progress": {"scene": scenes.get(cur) if cur in visited else None, "scenes_visited": len(visited),
                         "round": turn.get("round"), "combat": bool(state.get("combat")),
                         "outcome": state.get("outcome")}}
    # the menu picture is not stored: list_saves picks it at read time (media.menu_picture), so a save written by an
    # older build that pinned a map background id gets the corrected choice too


def pending_reason(state: dict) -> str | None:
    if state.get("pending"):
        return "pending_check"
    pause = state.get("pause")
    if isinstance(pause, dict) and pause.get("kind") == "transition":
        return "transition_in_progress"
    return None


class Playthroughs:
    def __init__(self, store: Store, reducer: Reducer | None = None, initializer: Initializer | None = None,
                 viewer: Viewer | None = None, engine: EngineAdapter | None = None) -> None:
        self.store = store
        self.engine = engine or EngineAdapter()
        self.reducer: Reducer = reducer or self.engine.reduce
        self.initializer: Initializer = initializer or self.engine.init
        self.viewer: Viewer = viewer or self.engine.view

    def view(self, info: dict, state: dict, actor: Actor, lan: bool) -> dict:
        """The state as this principal may see it (never the GM view for a player / no-GM host)."""
        aud = audience_for(actor, lan, info["mode"], info["test"], state)
        with self.store.sm() as db:
            version = self._version(db, info["campaign_id"], info["campaign_version"])
        return self.role_view(state, version, aud)

    def _sound(self, state: dict, version: dict) -> soundpack.SoundPack | None:
        """B5.4: the finished set this game sounds with; None: no set is on, the game sounds as before."""
        cid = (version.get("campaign") or {}).get("id")
        return soundpack.for_game(self.store.data_dir, state.get("id"), cid) if cid else None

    def role_view(self, state: dict, version: dict, aud: Audience, here: bool = False) -> dict:
        """The engine's role view; an icon is named only when the store really has it: an id of the imported media
        pack, or (0.3.2 «медиа прикреплено, но не видно») an image the Workshop uploaded from a local file — its row
        in `assets` and its file on disk. Any other id is dropped, so a client never requests a missing file."""
        from app.store import media
        view = self.viewer(state, version, aud)
        stage.dress(view, state, version, {"gm": "gm", "heroes": "hero"}.get(aud.kind, "public"), media.available_ids(self.store),
                    self._sound(state, version), here)
        names = view.get("names")
        if isinstance(names, dict):
            have = media.available_ids(self.store)
            wanted = {e["icon"] for e in names.values() if isinstance(e, dict) and isinstance(e.get("icon"), str)}
            have = have | media.uploaded_ids(self.store, wanted - have)
            for entry in names.values():
                if isinstance(entry, dict) and entry.get("icon") and entry["icon"] not in have:
                    entry["icon"] = None
        return view

    def read_log(self, log: list[dict], state: dict, version: dict, aud: Audience, view: dict | None = None,
                 live: bool = True, here: bool = False) -> list[dict]:
        """The log as this audience may read it, with the sounds and effects bound to its moments (``app.game.stage``).
        ``live``: False for whoever connects now or asks again about an old command — the past is not played."""
        from app.store import media
        out = visible_log(log, aud)
        if not stage.told(version):
            return out
        if view is None:
            view = self.role_view(state, version, aud) if live and stage.sounds(log, version) else {}
        return stage.dress_log(out, log, view, state, version, _viewers(aud), media.available_ids(self.store), live,
                               self._sound(state, version), here)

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
        if not test and campaign_id.startswith(EDITOR_TEST_PREFIXES):
            # hidden editor-test versions (test-from-draft / Workshop debug) never back a real, saveable game
            raise Invalid("test_version_not_playable", "Тестовая версия черновика доступна только для теста в "
                          "Мастерской", campaign_id=campaign_id)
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

    def log_window(self, pid: str, after_seq: int, upto_seq: int, max_rows: int = 512) -> tuple[list[dict], bool]:
        """F09: the committed log entries of this playthrough with ``after_seq < seq <= upto_seq``, in seq order
        (unfiltered — the caller applies the audience). Read from the command registry (each committed command
        stores its whole log; seqs are contiguous across commits). Walks the newest commits first and stops at the
        one holding ``after_seq + 1``, so after a resume (which rewinds the counter) only the current timeline is
        read. ``complete`` is False when the kept registry tail no longer reaches back that far."""
        if upto_seq <= after_seq:
            return [], True
        got: dict[int, dict] = {}
        complete = False
        seen = 0
        with self.store.sm() as db:
            q = (select(PlaythroughCommandRow.result_json).where(PlaythroughCommandRow.playthrough_id == pid)
                 .order_by(PlaythroughCommandRow.revision.desc(), text("rowid DESC")))
            for raw in db.scalars(q):
                seen += 1
                if seen > max_rows:
                    break
                try:
                    res = json.loads(raw)
                except ValueError:
                    continue
                if res.get("status") != "committed":
                    continue
                seqs = [e.get("seq") for e in res.get("log") or [] if isinstance(e, dict) and isinstance(e.get("seq"), int)]
                if not seqs or min(seqs) > upto_seq:
                    continue          # a commit newer than the rendered state (or one without entries)
                for e in res["log"]:
                    s = e.get("seq") if isinstance(e, dict) else None
                    if isinstance(s, int) and after_seq < s <= upto_seq and s not in got:
                        got[s] = e
                if min(seqs) <= after_seq + 1:
                    complete = True
                    break
        return [got[s] for s in sorted(got)], complete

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
        """Leaving the editor test clears its state (master task §5.4): the playthrough, its commands and its hidden
        ``__test__.`` version when no other test plays it (Q21). Only test playthroughs."""
        with self.store.lock, self.store.sm() as db:
            r = self._row(db, pid)
            if not r.test:
                raise Conflict("not_a_test", "Удалять можно только тестовое прохождение", id=pid)
            cid, ver = r.campaign_id, r.campaign_version
            for c in db.scalars(select(PlaythroughCommandRow).where(PlaythroughCommandRow.playthrough_id == pid)):
                db.delete(c)
            db.delete(r)
            db.flush()
            if cid.startswith(EDITOR_TEST_PREFIXES[0]):
                used = db.scalar(select(func.count()).select_from(PlaythroughRow).where(
                    PlaythroughRow.campaign_id == cid, PlaythroughRow.campaign_version == ver))
                hv = db.get(CampaignVersionRow, (cid, ver))
                if hv is not None and not used:
                    db.delete(hv)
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
                self._record_rejection(db, pid, cmd, h, actor, r.revision, result)
                db.commit()
                return result
            ctx = PlayCtx(playthrough_id=pid, command_id=cmd.command_id,
                          version=self._version(db, r.campaign_id, r.campaign_version), test=bool(r.test),
                          mode=r.mode)
            out = self.reducer(json.loads(r.state_json), cmd, actor, ctx)   # gated errors propagate: nothing stored
            if out.rejected is not None or out.state is None:
                code, msg = out.rejected or ("rejected", "")
                result = {"command_id": cmd.command_id, "status": "rejected", "revision": r.revision,
                          "error": {"code": code, "message": msg}}
                self._record_rejection(db, pid, cmd, h, actor, r.revision, result)
                db.commit()
                return result
            r.revision += 1
            r.state_json = json.dumps(out.state, ensure_ascii=False)
            r.updated_at = utcnow()
            result = {"command_id": cmd.command_id, "status": "committed", "revision": r.revision,
                      "data": out.data, "log": out.log}
            self._record(db, pid, cmd, h, actor, r.revision, result)
            if r.revision % COMMAND_PRUNE_EVERY == 0:
                self._prune_commands(db, pid, r.revision)
            db.commit()
            return result

    @staticmethod
    def _prune_commands(db: Session, pid: str, revision: int) -> int:
        """Q20: drop registry rows older than the kept tail (see COMMAND_TAIL)."""
        old = db.scalars(select(PlaythroughCommandRow).where(PlaythroughCommandRow.playthrough_id == pid,
                                                             PlaythroughCommandRow.revision < revision - COMMAND_TAIL)).all()
        for c in old:
            db.delete(c)
        return len(old)

    @classmethod
    def _record_rejection(cls, db: Session, pid: str, cmd: PlayCommand, h: str, actor: Actor, rev: int,
                          result: dict) -> None:
        """C-SRV-05: record a refusal, keeping only the newest REJECTED_TAIL refusals of this revision."""
        cls._record(db, pid, cmd, h, actor, rev, result)
        db.flush()
        rows = db.scalars(select(PlaythroughCommandRow).where(
            PlaythroughCommandRow.playthrough_id == pid, PlaythroughCommandRow.revision == rev,
            PlaythroughCommandRow.result_json.like('%"status": "rejected"%'))
            .order_by(text("rowid DESC"))).all()        # insertion order (SQLite): the newest first
        for old in rows[REJECTED_TAIL:]:
            if old.command_id != cmd.command_id:
                db.delete(old)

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
            if state.get("started") is False:     # a lobby / not yet started game: nothing to save
                raise Conflict("not_started", "Игра ещё не начата — сохранять нечего", id=pid)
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
            self._prune_commands(db, pid, r.revision)       # Q20: the save is a consistent point to trim the tail
            db.commit()   # one transaction: a failure leaves the old save and the active playthrough
            return {"playthrough_id": pid, "revision": r.revision, "saved_at": now, "summary": summary}

    def exit_unsaved(self, pid: str) -> None:
        """«Выйти без сохранения»: unsaved progress is dropped on the server too, not only in the UI. The live row
        goes back to the last manual save (or keeps the never-saved state, which nothing can continue) and leaves
        the active status, so later commands are refused and only resume-from-save continues the playthrough."""
        with self.store.lock, self.store.sm() as db:
            r = self._row(db, pid)
            if r.status != "active":
                return
            self._drop_unsaved(db, r, utcnow())
            db.commit()

    @staticmethod
    def _drop_unsaved(db: Session, r: PlaythroughRow, now: str) -> None:
        s = db.get(PlaythroughSaveRow, r.id)
        if s is not None:
            r.state_json = s.state_json
            r.revision += 1          # clients holding the abandoned revisions are refused
        r.status, r.updated_at = "exited", now

    def close_unsaved_on_startup(self) -> list[str]:
        """Once when the app opens: there is no autosave, so progress not saved with «Сохранить и завершить»
        does not survive an exit or a crash. Every active, started, non-test playthrough is treated like
        «Выйти без сохранения» (exit_unsaved): back to its last manual save (if any) and status ``exited``.
        Not started playthroughs (open lobbies) are kept. Returns the ids that were closed."""
        closed: list[str] = []
        with self.store.lock, self.store.sm() as db:
            rows = db.scalars(select(PlaythroughRow).where(PlaythroughRow.status == "active",
                                                           PlaythroughRow.test == 0)).all()
            now = utcnow()
            for r in rows:
                try:
                    started = json.loads(r.state_json).get("started") is not False
                except (ValueError, AttributeError):
                    started = True
                if not started:
                    continue
                self._drop_unsaved(db, r, now)
                closed.append(r.id)
            db.commit()
        return closed

    def purge_tests_on_startup(self) -> int:
        """Once when the app opens: editor-test playthroughs never survive a restart (master task §5.4). Deletes every test row with its commands, then the hidden
        ``__test__.`` campaign versions no playthrough references any more. Returns the number of test rows."""
        with self.store.lock, self.store.sm() as db:
            rows = db.scalars(select(PlaythroughRow).where(PlaythroughRow.test != 0)).all()
            for r in rows:
                for c in db.scalars(select(PlaythroughCommandRow)
                                    .where(PlaythroughCommandRow.playthrough_id == r.id)).all():
                    db.delete(c)
                db.delete(r)
            db.flush()
            in_use = {(c, v) for c, v in db.execute(select(PlaythroughRow.campaign_id,
                                                           PlaythroughRow.campaign_version))}
            hidden = db.scalars(select(CampaignVersionRow).where(
                CampaignVersionRow.campaign_id.startswith(EDITOR_TEST_PREFIXES[0], autoescape=True))).all()
            for v in hidden:
                if (v.campaign_id, v.version) not in in_use:
                    db.delete(v)
            db.commit()
            return len(rows)

    def get_save(self, pid: str) -> dict | None:
        with self.store.sm() as db:
            s = db.get(PlaythroughSaveRow, pid)
            if s is None:
                return None
            return {"playthrough_id": pid, "revision": s.revision, "saved_at": s.saved_at,
                    "summary": json.loads(s.summary_json), "state": json.loads(s.state_json)}

    def has_save(self, pid: str) -> bool:
        with self.store.sm() as db:
            return db.scalar(select(PlaythroughSaveRow.playthrough_id)
                             .where(PlaythroughSaveRow.playthrough_id == pid)) is not None

    def list_saves(self) -> list[dict]:
        """One entry per (non-test) playthrough that has a save; public data only."""
        with self.store.sm() as db:
            rows = db.execute(select(PlaythroughSaveRow, PlaythroughRow)
                              .join(PlaythroughRow, PlaythroughRow.id == PlaythroughSaveRow.playthrough_id)
                              .where(PlaythroughRow.test == 0)
                              .order_by(PlaythroughSaveRow.saved_at.desc())).all()
            from app.store import media

            ills = media.illustration_ids(self.store)
            versions: dict[tuple[str, int], dict | None] = {}
            out = []
            for s, p in rows:
                summary = json.loads(s.summary_json)
                # 0.3.2: the picture is chosen now, by the one rule (an explicit illustration, never a map background);
                # an older summary's stored "image" (the D0 map-art choice) is replaced, not trusted
                key = (s.campaign_id, s.campaign_version)
                if key not in versions:
                    ver = db.get(CampaignVersionRow, key)
                    versions[key] = json.loads(ver.data_json) if ver else None
                summary["image"] = media.menu_picture(json.loads(s.state_json), versions[key], ills) if ills else None
                out.append({"playthrough_id": s.playthrough_id, "campaign_id": s.campaign_id,
                            "campaign_version": s.campaign_version, "mode": p.mode, "saved_at": s.saved_at,
                            "status": p.status, "unsaved_progress": p.status == "active" and p.state_json != s.state_json,
                            **summary})
            return out

    def resume(self, pid: str, *, discard_unsaved: bool = False) -> dict:
        """Continue the same playthrough from its save: same heroes, same pinned version, new revision.

        S1: asked again for a game that already runs exactly from its save (a double click, a second window, a retry
        after a lost answer) it changes nothing: no new revision, ``resumed`` False. A running game that has gone on
        is never rolled back without ``discard_unsaved``."""
        with self.store.lock, self.store.sm() as db:
            r = self._row(db, pid)
            s = db.get(PlaythroughSaveRow, pid)
            if r.test or s is None:
                raise NotFound("no_save", "У этого прохождения нет сохранения", id=pid)
            saved = json.loads(s.state_json)
            state = self.engine.settle(saved, self._version(db, r.campaign_id, r.campaign_version))
            state_json = s.state_json if state is saved else json.dumps(state, ensure_ascii=False)
            if r.status == "active" and not discard_unsaved:
                if r.state_json == state_json:
                    return self.info(r) | {"state": json.loads(r.state_json), "resumed": False}
                raise Conflict("unsaved_progress", "Есть несохранённый прогресс; он будет потерян при продолжении "
                                                   "с сохранения", id=pid)
            r.state_json = state_json
            r.revision = max(r.revision, s.revision) + 1   # clients holding older revisions are refused
            r.status, r.updated_at = "active", utcnow()
            db.commit()
            return self.info(r) | {"state": json.loads(r.state_json), "resumed": True}
