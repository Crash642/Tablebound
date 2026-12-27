"""Independent narrative points (master task §4.3 first bullet, §4.6, M09).

A narrative point (``world.NarrativePoint`` on a scene) is prepared author text (+ optional prepared
audio). It is NOT a trigger: it starts no quest/event/encounter by itself.

Activation
  * ``area`` given: after each hero step, on scene entry and after each turn end, the living heroes of
    the scene standing inside the area are counted: ``any`` >= 1, ``n`` >= min(n, living heroes)
    (a dead hero never makes a point impossible), ``all`` = every living hero of the scene.
  * ``area`` empty (e.g. a no-grid scene): activates when the party enters the scene.
  * One-shot by default; ``repeat=True`` re-activates only after the condition was false again
    (leave and come back), never on every step.

Pause
  Activation creates ``Playthrough.pause = Pause(kind="narrative", id=<point id>, awaiting=...,
  data={text_id, text, audio, scene})``. While it is open the engine gate refuses every turn/move
  command (``paused``), so no parallel turns exist. Who acknowledges (core ``ack``):
    GM / editor-test mode -> ["gm"]; solo -> the first living hero (one player);
    no-GM group -> every living hero (each controller acknowledges its heroes).
  A disconnected player never blocks forever: the host / GM sends ``narrative_skip_wait
  {heroes?}`` (no wall clock in the engine). ``ack`` with accept=false also ends the narration.
  When the pause closes the game resumes at the very same turn boundary: the active hero keeps
  the remaining movement and nothing is spent (narration is not an action); if the pause opened
  between turns the engine advances to the next actor only now.
  Another point activating while a pause is open is queued and shown right after.
Audio
  ``audio`` is optional data for the client. The text is always in the pause payload, the
  acknowledgement never waits for audio, a missing/broken audio file therefore never blocks.
  Ordinary SFX / music / atmosphere ops never create a pause.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field

from app.game.engine import Cmd
from app.game.stage import line_key
from app.game.state import Character, EngineReject, Pause
from app.game.world import NarrativePoint
from app.game.world_ops import in_rects, living_heroes, require_host_or_gm, wstate

if TYPE_CHECKING:
    from app.game.engine import Hooks, Tx


def _st(tx: "Tx") -> dict[str, Any]:
    st = wstate(tx, "narrative")
    st.setdefault("fired", {})
    st.setdefault("armed", {})
    st.setdefault("queue", [])
    st.setdefault("done", [])
    return st


def _key(scene: str, p: NarrativePoint) -> str:
    return f"{scene}:{p.id}"


def _met(tx: "Tx", scene: str, p: NarrativePoint, reason: str) -> bool:
    if not p.area:
        return reason == "scene_enter"
    living = living_heroes(tx, scene)
    if not living:
        return False
    inside = [h for h in living if in_rects(h.pos.cell(), p.area)]
    if p.who == "any":
        return len(inside) >= 1
    if p.who == "n":
        return len(inside) >= min(p.n, len(living))
    return len(inside) == len(living)


def _awaiting(tx: "Tx") -> list[str]:
    if tx.pt.mode in ("gm", "test"):
        return ["gm"]
    living = [h.id for h in tx.pt.hero_chars() if h.alive]
    if tx.pt.mode == "solo":
        return living[:1]
    return living


def queue_line(tx: "Tx", text_id: str, audio: str | None, ref: str | None = None) -> None:
    """Queue a selected scripted line using the ordinary narrative acknowledgements. A line is where it is said
    (``ref``), not its words: two places with the same words wait side by side, each with its own voice."""
    st = _st(tx)
    key = f"{tx.pt.scene}:{ref or text_id}"
    st.setdefault("lines", {})[key] = {"text_id": text_id, "audio": audio, "ref": ref} if ref else audio
    _activate(tx, key)


def _point(tx: "Tx", key: str) -> NarrativePoint | None:
    scene, pid = key.split(":", 1)
    lines = _st(tx).get("lines", {})
    if key in lines:
        x = lines[key]
        if isinstance(x, dict):
            return NarrativePoint(id=x["text_id"], text_id=x["text_id"], audio=x["audio"])
        return NarrativePoint(id=pid, text_id=pid, audio=x)       # a save of a build that knew only the words
    return next((p for p in tx.ctx.scene_def(scene).narrative if p.id == pid), None)


def _open(tx: "Tx", key: str) -> None:
    p = _point(tx, key)
    if p is None:
        return
    scene = key.split(":", 1)[0]
    text = tx.ctx.version.campaign.texts.get(p.text_id, "")
    lines = _st(tx).get("lines", {})
    if key in lines:            # a scripted line knows where it is said (None: queued by an older build)
        ref = lines[key]["ref"] if isinstance(lines[key], dict) else None
    else:
        ref = f"p:{scene}/{p.id}"
    play = tx.play_id()
    tx.pt.pause = Pause(kind="narrative", id=p.id, awaiting=_awaiting(tx),
                        data={"key": key, "scene": scene, "text_id": p.text_id, "text": text, "audio": p.audio,
                              "ref": ref, "play": play})
    tx.log("narrative", "all", point=p.id, scene=scene, text_id=p.text_id, audio=p.audio,
           awaiting=list(tx.pt.pause.awaiting), text=text,       # D23: the chronicle shows the words, not an id
           **({"key": line_key(tx.pt.campaign_id, ref), "play": play} if ref else {}))


def _activate(tx: "Tx", key: str) -> None:
    st = _st(tx)
    st["fired"][key] = int(st["fired"].get(key, 0)) + 1
    if tx.pt.pause is None:
        _open(tx, key)
    elif key not in st["queue"]:
        st["queue"].append(key)


def evaluate(tx: "Tx", reason: str) -> None:
    if not tx.pt.started or tx.pt.scene is None or tx.pt.outcome is not None:
        return
    st = _st(tx)
    if tx.pt.pause is None and st["queue"]:
        _open(tx, st["queue"].pop(0))
    scene = tx.pt.scene
    for p in tx.ctx.scene_def(scene).narrative:
        key = _key(scene, p)
        if not p.repeat and st["fired"].get(key):
            continue
        met = _met(tx, scene, p, reason)
        armed = st["armed"].get(key, True)
        if met and armed:
            if p.area:
                st["armed"][key] = False
            _activate(tx, key)
        elif not met and p.area:
            st["armed"][key] = True


# ------------------------------------------------------------------ hooks

def _move_step(tx: "Tx", ch: Character, cell: tuple[int, int]) -> None:
    if ch.side == "hero":
        evaluate(tx, "move")
    return None


def _scene_entered(tx: "Tx", **_: Any) -> None:
    evaluate(tx, "scene_enter")


def _turn_ended(tx: "Tx", **_: Any) -> None:
    evaluate(tx, "turn")


def _resolve(tx: "Tx", pause: Pause, accepted: bool) -> None:
    st = _st(tx)
    st["done"].append(pause.data.get("key", pause.id))
    tx.log("narrative_done", "all", point=pause.id)
    if tx.pt.pause is None and st["queue"]:
        _open(tx, st["queue"].pop(0))
    elif tx.pt.campaign_id == "witches_spoon" and tx.pt.pause is None:
        outcome = tx.pt.world.get("spoon", {}).pop("ending", None)
        if outcome:
            tx.pt.outcome = outcome
            tx.log("outcome", "all", outcome=outcome, reason="terminal_scene", scene=tx.pt.scene)


def _hero_fallen(tx: "Tx", character: str = "", **_: Any) -> None:
    """The one who fell after the narration had opened (its own effects struck) is not waited for while a living hero
    still reads: the party goes on without the fallen player's phone. The last reader stays (the end of the game)."""
    pause = tx.pt.pause
    if pause is not None and pause.kind == "narrative" and character in pause.awaiting and len(pause.awaiting) > 1:
        pause.awaiting.remove(character)


# ------------------------------------------------------------------ command: skip a disconnected player's wait

class NarrativeSkipWaitCmd(Cmd):
    type: Literal["narrative_skip_wait"] = "narrative_skip_wait"
    heroes: list[str] | None = Field(default=None, max_length=8)   # None = everyone still awaited


def _h_skip_wait(tx: "Tx", cmd: NarrativeSkipWaitCmd) -> None:
    require_host_or_gm(tx)
    pause = tx.pt.pause
    if pause is None or pause.kind != "narrative":
        raise EngineReject("not_paused", "no narration is waiting")
    drop = list(pause.awaiting) if cmd.heroes is None else [h for h in cmd.heroes if h in pause.awaiting]
    if not drop:
        raise EngineReject("not_awaited", "nobody of those is awaited")
    for h in drop:
        pause.awaiting.remove(h)
    tx.log("narrative_wait_skipped", "all", point=pause.id, skipped=drop, awaiting=list(pause.awaiting))
    if not pause.awaiting:
        tx.pt.pause = None
        tx.log("pause_ended", "all", kind=pause.kind, id=pause.id, accepted=True)
        _resolve(tx, pause, True)


def install(hooks: "Hooks") -> None:
    hooks.move_step.append(_move_step)
    hooks.on("scene_entered", _scene_entered)
    hooks.on("turn_ended", _turn_ended)
    hooks.on("character_died", _hero_fallen)
    hooks.pause_resolvers["narrative"] = _resolve
    hooks.register_command(NarrativeSkipWaitCmd, _h_skip_wait, allowed_in_pause=True)
