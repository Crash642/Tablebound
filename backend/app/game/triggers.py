"""Typed game triggers (master task §4.3 second bullet, M08). Independent from narrative points.

Sources (``world.Trigger.source``) and the engine hook that drives each one:

  area        — a living hero ENTERS a cell of ``area`` (``hooks.move_step``; moving inside the area
                does not re-enter; arriving on a scene only records who is inside)
  object      — a successful interaction with placement ``object_id`` (``object_interacted``)
  scene_enter — the party enters the trigger's scene (``scene_entered``; every entry, ``once`` limits)
  turn        — a living hero's turn ended on the scene (``turn_ended``)
  round       — a new round started on the scene (``round_started``)
  flag        — ``flag_set`` of ``condition.flag`` (or of any flag when no flag is named) and the condition holds
  quest       — a quest changed state (``quest_updated`` from quests.py) and the condition holds
  dialogue    — a dialogue choice (``dialogue_choice`` from dialogue.py); ``object_id`` names the
                dialogue id or ``<dialogue id>:<option id>``

Rules: several triggers firing on the same occasion run in a deterministic order (``order``, then id);
``once`` (default) triggers fire at most once per playthrough (state ``world.triggers.fired``);
the condition is evaluated with the hero that caused the occasion; a trigger never re-enters
itself during its own ops (flag loops); nothing fires on idle, a frame, a rejected or a replayed
command — triggers only react to engine events produced by an executed command. Ops run through
``world_ops.safe_apply``: spawns only from pinned encounters into legal free cells (mask, objects,
occupancy) within the world spawn limit, items only from pinned items/item groups; anything else is
refused with a GM log and the trigger stays unused. An occasion that does not come twice (a flag, a quest, an answer,
the arrival) is not lost when the scene is only too full at that moment: the trigger waits (``world.triggers.waiting``)
and fires at the end of the first turn that finds room. Movement stops on an area trigger only when its
ops explicitly end the turn (``end_turn``) or open a pause.

GM command ``gm_fire_trigger {trigger}``: GM only; scene of the trigger = current scene; ``once``
and the condition still apply.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field

from app.game.catalog import OpEndTurn
from app.game.engine import Cmd, StepSignal
from app.game.state import Character, EngineReject
from app.game.world import Trigger
from app.game.world_ops import (condition_ok, in_rects, living_heroes, preflight, require_gm, safe_apply, spawn_anchor,
                                wstate)

if TYPE_CHECKING:
    from app.game.engine import Hooks, Tx


ONE_TIME = frozenset({"flag", "quest", "dialogue", "scene_enter"})      # sources whose occasion does not come again


def _key(scene: str, t: Trigger) -> str:
    return f"{scene}:{t.id}"


def _scene_triggers(tx: "Tx", source: str) -> list[Trigger]:
    if tx.pt.scene is None:
        return []
    ts = [t for t in tx.ctx.scene_def(tx.pt.scene).triggers if t.source == source]
    return sorted(ts, key=lambda t: (t.order, t.id))


def _default_hero(tx: "Tx") -> Character | None:
    act = tx.active_hero()
    if act is not None and act.alive:
        return act
    living = living_heroes(tx, tx.pt.scene)
    return living[0] if living else None


def _firing(tx: "Tx") -> set[str]:
    return tx.__dict__.setdefault("_world_triggers_firing", set())


def used(tx: "Tx", scene: str, t: Trigger) -> bool:
    return bool(wstate(tx, "triggers").get("fired", {}).get(_key(scene, t)))


def _cell(tx: "Tx", t: Trigger, hero: Character | None, anchor: tuple[int, int] | None) -> tuple[int, int] | None:
    if anchor is None and t.area:
        anchor = (t.area[0].x, t.area[0].y)
    return spawn_anchor(tx, anchor, hero)


def _full(tx: "Tx", t: Trigger, hero: Character | None, cell: tuple[int, int] | None) -> bool:
    """Only the room is missing — in the number the scene may hold or in free cells here: the step would run if some of
    those who stand on the scene were not there."""
    return preflight(tx, list(t.ops), hero, hero, cell) in ("spawn_limit", "no_space")


def fire(tx: "Tx", t: Trigger, hero: Character | None, anchor: tuple[int, int] | None, how: str) -> bool:
    """Fire one trigger of the current scene if allowed. Returns True when its ops ran."""
    assert tx.pt.scene is not None
    key = _key(tx.pt.scene, t)
    fired: dict[str, int] = wstate(tx, "triggers").setdefault("fired", {})
    if (t.once and fired.get(key)) or key in _firing(tx):
        return False
    if not condition_ok(tx, t.condition, hero):
        return False
    cell = _cell(tx, t, hero, anchor)
    waits = t.source in ONE_TIME and _full(tx, t, hero, cell)
    fired[key] = int(fired.get(key, 0)) + 1
    _firing(tx).add(key)
    try:
        ok = safe_apply(tx, list(t.ops), hero, hero, f"trigger:{t.id}", cell, say=f"t:{tx.pt.scene}/{t.id}")
    finally:
        _firing(tx).discard(key)
    if not ok:
        fired[key] -= 1
        if fired[key] <= 0:
            del fired[key]
        waiting = wstate(tx, "triggers").setdefault("waiting", []) if waits else []
        if waits and key not in waiting:
            waiting.append(key)
        return False
    if key in ((tx.pt.world.get("triggers") or {}).get("waiting") or []):       # it has come by itself: not a second time
        tx.pt.world["triggers"]["waiting"].remove(key)
    tx.log("trigger_fired", "gm", trigger=t.id, scene=tx.pt.scene, how=how, hero=hero.id if hero else None)
    return True


def _fire_all(tx: "Tx", ts: list[Trigger], hero: Character | None, anchor: tuple[int, int] | None,
              how: str) -> list[Trigger]:
    return [t for t in ts if fire(tx, t, hero, anchor, how)]


# ------------------------------------------------------------------ hook handlers

def _room(tx: "Tx", **_: Any) -> None:
    """Somebody may have fallen or left: what waited for room on this scene happens now, by the usual rules."""
    waiting: list[str] = (tx.pt.world.get("triggers") or {}).get("waiting") or []
    if not waiting or tx.pt.scene is None:
        return
    act = _default_hero(tx)
    for t in sorted(tx.ctx.scene_def(tx.pt.scene).triggers, key=lambda t: (t.order, t.id)):
        key = _key(tx.pt.scene, t)
        if key not in waiting:
            continue
        # room may come in the turn of a hero who does not carry what the step asks for: whoever of the party fits it gets it
        hero = next((h for h in (act, *living_heroes(tx, tx.pt.scene)) if h is not None and condition_ok(tx, t.condition, h)), None)
        if hero is not None and not _full(tx, t, hero, _cell(tx, t, hero, None)):
            waiting.remove(key)
            fire(tx, t, hero, None, t.source)


def _inside(tx: "Tx") -> dict[str, list[str]]:
    return wstate(tx, "triggers").setdefault("inside", {})


def _move_step(tx: "Tx", ch: Character, cell: tuple[int, int]) -> StepSignal | None:
    if ch.side != "hero" or tx.pt.scene is None:
        return None
    inside = _inside(tx)
    entering: list[Trigger] = []
    for t in _scene_triggers(tx, "area"):
        key = _key(tx.pt.scene, t)
        now = in_rects(tuple(cell), t.area)  # type: ignore[arg-type]
        members = inside.setdefault(key, [])
        if now and ch.id not in members:
            members.append(ch.id)
            entering.append(t)
        elif not now and ch.id in members:
            members.remove(ch.id)
    fired = _fire_all(tx, entering, ch, None, "area")
    if any(isinstance(op, OpEndTurn) for t in fired for op in t.ops):
        return StepSignal(stop=True, end_turn=False, reason="trigger")
    return None


def _scene_entered(tx: "Tx", scene: str = "", **_: Any) -> None:
    inside = _inside(tx)
    for t in _scene_triggers(tx, "area"):
        inside[_key(scene, t)] = sorted(h.id for h in living_heroes(tx, scene) if in_rects(h.pos.cell(), t.area))
    _fire_all(tx, _scene_triggers(tx, "scene_enter"), _default_hero(tx), None, "scene_enter")


def _object_interacted(tx: "Tx", hero: str = "", object: str = "", **_: Any) -> None:
    ts = [t for t in _scene_triggers(tx, "object") if t.object_id == object]
    if not ts:
        return
    obj = tx.scene_state().objects.get(object)
    anchor = (obj.x, obj.y) if obj is not None and obj.x is not None and obj.y is not None else None
    _fire_all(tx, ts, tx.pt.characters.get(hero), anchor, "object")


def _turn_ended(tx: "Tx", character: str = "", **_: Any) -> None:
    ch = tx.pt.characters.get(character)
    if ch is None or ch.side != "hero" or not ch.alive or ch.pos.scene != tx.pt.scene:
        return
    _fire_all(tx, _scene_triggers(tx, "turn"), ch, None, "turn")


def _round_started(tx: "Tx", **_: Any) -> None:
    _fire_all(tx, _scene_triggers(tx, "round"), _default_hero(tx), None, "round")


def _flag_set(tx: "Tx", flag: str = "", value: bool = True, **_: Any) -> None:
    ts = [t for t in _scene_triggers(tx, "flag") if t.condition.flag in (None, flag)]
    _fire_all(tx, ts, _default_hero(tx), None, "flag")


def _quest_updated(tx: "Tx", hero: str | None = None, **_: Any) -> None:
    h = tx.pt.characters.get(hero or "") or _default_hero(tx)
    _fire_all(tx, _scene_triggers(tx, "quest"), h, None, "quest")


def _dialogue_choice(tx: "Tx", dialogue: str = "", option: str = "", hero: str | None = None, **_: Any) -> None:
    ts = [t for t in _scene_triggers(tx, "dialogue") if t.object_id in (dialogue, f"{dialogue}:{option}")]
    _fire_all(tx, ts, tx.pt.characters.get(hero or "") or _default_hero(tx), None, "dialogue")


# ------------------------------------------------------------------ GM command

class GmFireTriggerCmd(Cmd):
    type: Literal["gm_fire_trigger"] = "gm_fire_trigger"
    trigger: str = Field(min_length=1, max_length=64)


def _h_gm_fire_trigger(tx: "Tx", cmd: GmFireTriggerCmd) -> None:
    require_gm(tx)
    if tx.pt.scene is None:
        raise EngineReject("unknown_trigger", "no active scene")
    t = next((t for t in tx.ctx.scene_def(tx.pt.scene).triggers if t.id == cmd.trigger), None)
    if t is None:
        raise EngineReject("unknown_trigger", "that trigger is not prepared on this scene")
    if t.once and used(tx, tx.pt.scene, t):
        raise EngineReject("trigger_used", "that trigger has already fired")
    hero = _default_hero(tx)
    if not condition_ok(tx, t.condition, hero):
        raise EngineReject("condition_unmet", "the trigger's condition does not hold")
    if not fire(tx, t, hero, None, "gm"):
        raise EngineReject("trigger_refused", "the trigger's effect cannot be applied here")


# ------------------------------------------------------------------ installer

def install(hooks: "Hooks") -> None:
    hooks.move_step.append(_move_step)
    hooks.on("scene_entered", _scene_entered)
    hooks.on("object_interacted", _object_interacted)
    hooks.on("turn_ended", _turn_ended)
    hooks.on("turn_ended", _room)
    hooks.on("round_started", _round_started)
    hooks.on("flag_set", _flag_set)
    hooks.on("quest_updated", _quest_updated)
    hooks.on("dialogue_choice", _dialogue_choice)
    hooks.register_command(GmFireTriggerCmd, _h_gm_fire_trigger)
