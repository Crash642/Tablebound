"""Quests and secret motives (master task §4.5, M11, M12).

A quest is a reusable ``QuestDef`` template; ``Campaign.quests`` binds it to the party or to a hero slot.

Activation (optional link) — ``activation="initial"`` bindings start when the party first enters the
campaign; any other quest starts through a ``start_quest`` op (trigger, event, dialogue option,
interaction, reward). The core op is overridden here (``hooks.op_handlers["start_quest"]``).
A quest that is already known (active/done/failed/abandoned) is never restarted.

Completion (mandatory link) — ``QuestDef.objective``; progress changes ONLY from engine events of
executed commands (no polling, no recount on reconnect/replay):

  collect     item_gained of target / group member (by the quest hero for a personal quest)
  deliver     command ``quest_deliver`` (item of target / group handed over; ``area`` = NPC placement id
              or map region where it is accepted)
  use_item    hook event ``item_used`` (REQUESTED from CORE: ``_h_use_item`` does not emit it yet)
  defeat      character_died of a non-hero whose definition is target / in group (distinct characters)
  visit       scene_entered of scene ``area`` or a hero step into region ``area``
  interact    object_interacted with placement id / definition target or group (distinct objects)
  dialogue    dialogue_choice of dialogue target (``flag`` = option id, optional)
  event       event_fired of target / group member
  flag        flag ``objective.flag`` set true (also checked at activation)
  quest       quest target done (also checked at activation)
  real_world  a passed real-world challenge (challenges.py)

Each distinct progress key counts once; ``count`` reached -> ``done`` and the rewards run exactly once
(``rewarded``) through ``world_ops.safe_apply``. Other end states: ``abandoned`` (command
``quest_abandon``, only optional quests), ``failed`` (GM ``gm_quest_fail`` or a failed challenge).

State: ``Playthrough.quests[qid] = {status, progress, count, objective, secret, hero, optional, rewarded}``
(the shape ``views.py`` filters: a secret entry is shown only to its hero and the GM). Inactive quests
are NOT in ``Playthrough.quests`` so no view shows future quests. Progress keys live in
``world.quests.seen``. Secret motives: ``QuestDef.secret`` + a hero (slot binding, or the hero that
caused the ``start_quest``). Their logs use the audience ``hero:<id>``; refusals on another hero's
secret quest answer ``unknown_quest`` exactly like a non-existent one. In ``solo`` mode with several
heroes on one screen a secret motive is not assigned (no private channel).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field

from app.game.catalog import GroupDef, QuestDef
from app.game.engine import Cmd
from app.game.state import Character, EngineReject
from app.game.world_ops import is_gm, living_heroes, require_gm, require_turn, safe_apply, wstate

if TYPE_CHECKING:
    from app.game.engine import Hooks, Tx

END_STATES = ("done", "failed", "abandoned")


def _st(tx: "Tx") -> dict[str, Any]:
    st = wstate(tx, "quests")
    st.setdefault("init", False)
    st.setdefault("seen", {})
    return st


def _def(tx: "Tx", qid: str) -> QuestDef | None:
    d = tx.ctx.catalog.defs.get(qid)
    return d if isinstance(d, QuestDef) else None


def audience(q: dict[str, Any]) -> str:
    return f"hero:{q['hero']}" if q.get("secret") and q.get("hero") else "all"


def _matches(tx: "Tx", d: QuestDef, ref: str | None, placement: str | None = None) -> bool:
    o = d.objective
    if o.target is not None and o.target in (ref, placement):
        return True
    if o.group is not None and ref is not None and isinstance(tx.ctx.catalog.defs.get(o.group), GroupDef):
        return ref in tx.ctx.catalog.group_members(o.group)
    return False


def _binding(tx: "Tx", qid: str):
    return next((b for b in tx.ctx.version.campaign.quests if b.quest == qid), None)


# ------------------------------------------------------------------ activation

def activate(tx: "Tx", qid: str, source: Character | None, origin: str) -> bool:
    d = _def(tx, qid)
    if d is None:
        raise EngineReject("bad_reference", f"{qid} is not a pinned quest")
    if qid in tx.pt.quests:
        return False
    b = _binding(tx, qid)
    hero: str | None = None
    if b is not None and b.assigned_to == "hero_slot" and b.hero_slot is not None:
        if b.hero_slot >= len(tx.pt.heroes):
            tx.log("quest_not_assigned", "gm", quest=qid, reason="no_hero_in_slot")
            return False
        hero = tx.pt.heroes[b.hero_slot]
    elif d.secret:
        h = source if source is not None and source.side == "hero" else tx.active_hero()
        hero = h.id if h is not None else None
        if hero is None:
            tx.log("quest_not_assigned", "gm", quest=qid, reason="no_hero")
            return False
    secret = bool(d.secret and hero)
    if secret and tx.pt.mode == "solo" and len(tx.pt.heroes) > 1:
        tx.log("quest_not_assigned", "gm", quest=qid, reason="no_private_channel")
        return False
    if d.objective.type == "real_world":
        from app.game import challenges
        performer = hero or (source.id if source is not None and source.side == "hero" else None)
        if performer is None:
            act = tx.active_hero() or (living_heroes(tx)[0] if living_heroes(tx) else None)
            performer = act.id if act else None
        reason = challenges.assign_refusal(tx, d, performer)
        if reason is not None:
            tx.log("quest_not_assigned", "gm", quest=qid, reason=reason)
            return False
    q = {"status": "active", "progress": 0, "count": d.objective.count, "objective": d.objective.type,
         "secret": secret, "hero": hero, "optional": d.optional, "rewarded": False}
    tx.pt.quests[qid] = q
    tx.log("quest_started", audience(q), quest=qid, name=d.name, origin=origin)
    tx.emit("quest_updated", quest=qid, status="active", hero=hero)
    _check_state_objective(tx, qid, d)
    if d.objective.type == "real_world" and tx.pt.quests[qid]["status"] == "active":
        from app.game import challenges
        challenges.open_challenge(tx, qid, d, performer)  # type: ignore[arg-type]
    return True


def _check_state_objective(tx: "Tx", qid: str, d: QuestDef) -> None:
    o = d.objective
    if o.type == "flag" and o.flag and tx.pt.flags.get(o.flag):
        progress(tx, qid, f"flag:{o.flag}", None, fill=True)
    elif o.type == "quest" and o.target and tx.pt.quests.get(o.target, {}).get("status") == "done":
        progress(tx, qid, f"quest:{o.target}", None, fill=True)


def _op_start_quest(tx: "Tx", op: Any, source: Character | None, primary: Character | None, origin: str) -> None:
    activate(tx, op.quest, source, origin)


# ------------------------------------------------------------------ progress / completion

def progress(tx: "Tx", qid: str, key: str, hero: str | None, fill: bool = False) -> bool:
    q = tx.pt.quests.get(qid)
    if q is None or q["status"] != "active":
        return False
    if q.get("hero") and hero is not None and hero != q["hero"]:
        return False
    seen: list[str] = _st(tx)["seen"].setdefault(qid, [])
    if key in seen:
        return False
    seen.append(key)
    q["progress"] = q["count"] if fill else q["progress"] + 1
    tx.log("quest_progress", audience(q), quest=qid, progress=q["progress"], count=q["count"])
    if q["progress"] >= q["count"]:
        _complete(tx, qid, hero)
    return True


def _receiver(tx: "Tx", q: dict[str, Any], hero: str | None) -> Character | None:
    for cid in (q.get("hero"), hero):
        ch = tx.pt.characters.get(cid or "")
        if ch is not None and ch.alive and ch.side == "hero":
            return ch
    act = tx.active_hero()
    if act is not None and act.alive:
        return act
    living = living_heroes(tx, tx.pt.scene)
    return living[0] if living else None


def _complete(tx: "Tx", qid: str, hero: str | None) -> None:
    q = tx.pt.quests[qid]
    d = _def(tx, qid)
    q["status"] = "done"
    tx.log("quest_done", audience(q), quest=qid)
    # D02: the rewards/consequences of a secret motive are logged privately; the table only sees neutral effects
    with tx.private(q.get("hero") if q.get("secret") else None):
        if d is not None and d.rewards and not q["rewarded"]:
            rcv = _receiver(tx, q, hero)
            if safe_apply(tx, list(d.rewards), rcv, rcv, f"quest:{qid}", None, allow_end_turn=False):
                q["rewarded"] = True
                tx.log("quest_rewarded", audience(q), quest=qid, hero=rcv.id if rcv else None)
        tx.emit("quest_updated", quest=qid, status="done", hero=q.get("hero"))


def _active_of(tx: "Tx", otype: str) -> list[tuple[str, dict[str, Any], QuestDef]]:
    out = []
    for qid in sorted(tx.pt.quests):
        q = tx.pt.quests[qid]
        d = _def(tx, qid)
        if q["status"] == "active" and d is not None and d.objective.type == otype:
            out.append((qid, q, d))
    return out


# ------------------------------------------------------------------ hook listeners

def _scene_entered(tx: "Tx", scene: str = "", **_: Any) -> None:
    st = _st(tx)
    if not st["init"]:
        st["init"] = True
        for b in tx.ctx.version.campaign.quests:
            d = _def(tx, b.quest)
            if d is not None and d.activation == "initial":
                activate(tx, b.quest, None, "initial")
    for qid, q, d in _active_of(tx, "visit"):
        if d.objective.area == scene:
            progress(tx, qid, f"visit:{scene}", None)


def _moved_step(tx: "Tx", character: str = "", cell: list[int] | None = None, **_: Any) -> None:
    if cell is None or tx.pt.scene is None:
        return
    regions = {r.id: r for r in tx.map().regions}
    for qid, q, d in _active_of(tx, "visit"):
        r = regions.get(d.objective.area or "")
        if r is not None and any(rc.x <= cell[0] < rc.x + rc.w and rc.y <= cell[1] < rc.y + rc.h for rc in r.rects):
            progress(tx, qid, f"visit:{tx.pt.scene}:{r.id}", character)


def _item_gained(tx: "Tx", hero: str = "", item: str = "", origin: str = "", **_: Any) -> None:
    for qid, q, d in _active_of(tx, "collect"):
        if _matches(tx, d, item):
            progress(tx, qid, f"collect:{tx.pt.log_seq}:{item}", hero)


def _item_used(tx: "Tx", hero: str = "", item: str = "", **_: Any) -> None:
    for qid, q, d in _active_of(tx, "use_item"):
        if _matches(tx, d, item):
            progress(tx, qid, f"use:{tx.pt.log_seq}:{item}", hero)


def _character_died(tx: "Tx", character: str = "", source: str | None = None, **_: Any) -> None:
    ch = tx.pt.characters.get(character)
    if ch is None or ch.side == "hero":
        return
    for qid, q, d in _active_of(tx, "defeat"):
        if _matches(tx, d, ch.ref, ch.placement):
            progress(tx, qid, f"defeat:{ch.id}", None)


def _object_interacted(tx: "Tx", hero: str = "", object: str = "", **_: Any) -> None:
    obj = tx.scene_state().objects.get(object) if tx.pt.scene else None
    ref = obj.ref if obj is not None else None
    for qid, q, d in _active_of(tx, "interact"):
        if _matches(tx, d, ref, object):
            progress(tx, qid, f"interact:{tx.pt.scene}:{object}", hero)


def _flag_set(tx: "Tx", flag: str = "", value: bool = True, **_: Any) -> None:
    if not value:
        return
    for qid, q, d in _active_of(tx, "flag"):
        if d.objective.flag == flag:
            progress(tx, qid, f"flag:{flag}", None, fill=True)


def _quest_updated(tx: "Tx", quest: str = "", status: str = "", **_: Any) -> None:
    if status != "done":
        return
    for qid, q, d in _active_of(tx, "quest"):
        if d.objective.target == quest:
            progress(tx, qid, f"quest:{quest}", None, fill=True)


def _dialogue_choice(tx: "Tx", dialogue: str = "", option: str = "", hero: str | None = None, **_: Any) -> None:
    for qid, q, d in _active_of(tx, "dialogue"):
        if d.objective.target == dialogue and d.objective.flag in (None, option):
            progress(tx, qid, f"dialogue:{dialogue}:{option}", hero)


def _event_fired(tx: "Tx", event: str = "", hero: str | None = None, **_: Any) -> None:
    for qid, q, d in _active_of(tx, "event"):
        if _matches(tx, d, event):
            progress(tx, qid, f"event:{tx.pt.log_seq}:{event}", None)


# ------------------------------------------------------------------ commands

def visible_quest(tx: "Tx", qid: str) -> dict[str, Any]:
    """The quest if the actor may know it; otherwise the same error as for a missing quest."""
    q = tx.pt.quests.get(qid)
    a = tx.ctx.actor
    if q is not None and (not q.get("secret") or is_gm(tx) or (a.role == "player" and q.get("hero") in a.heroes)):
        return q
    raise EngineReject("unknown_quest", "no such quest")


class QuestDeliverCmd(Cmd):
    type: Literal["quest_deliver"] = "quest_deliver"
    hero: str
    quest: str = Field(min_length=1, max_length=96)


def _h_deliver(tx: "Tx", cmd: QuestDeliverCmd) -> None:
    ch = require_turn(tx, cmd.hero)
    q = visible_quest(tx, cmd.quest)
    d = _def(tx, cmd.quest)
    if d is None or d.objective.type != "deliver" or q["status"] != "active":
        raise EngineReject("not_deliverable", "nothing to deliver for that quest")
    if q.get("hero") and q["hero"] != ch.id:
        raise EngineReject("unknown_quest", "no such quest")
    item = next((it for it in ch.inventory if _matches(tx, d, it)), None)
    if item is None:
        raise EngineReject("no_item", "you do not carry what is asked for")
    area = d.objective.area
    if area:
        npc = next((c for c in tx.pt.characters.values() if c.placement == area and c.alive and tx.in_scene(c)
                    and not tx.is_secret_char(c)), None)
        region = next((r for r in tx.map().regions if r.id == area), None)
        near_npc = npc is not None and tx.distance(ch.pos.cell(), npc.pos.cell()) <= 1
        in_region = region is not None and any(
            ch.pos.cell() is not None and rc.x <= ch.pos.x < rc.x + rc.w and rc.y <= ch.pos.y < rc.y + rc.h  # type: ignore[operator]
            for rc in region.rects)
        if not (near_npc or in_region):
            raise EngineReject("too_far", "you are not where it can be handed over")
    ch.inventory.remove(item)
    tx.log("item_delivered", audience(q), hero=ch.id, item=item, quest=cmd.quest)
    progress(tx, cmd.quest, f"deliver:{tx.pt.log_seq}", ch.id)


class QuestAbandonCmd(Cmd):
    type: Literal["quest_abandon"] = "quest_abandon"
    quest: str = Field(min_length=1, max_length=96)


def _h_abandon(tx: "Tx", cmd: QuestAbandonCmd) -> None:
    q = visible_quest(tx, cmd.quest)
    a = tx.ctx.actor
    if q.get("secret"):
        if not (is_gm(tx) or (a.role == "player" and q.get("hero") in a.heroes)):
            raise EngineReject("unknown_quest", "no such quest")
    elif not (is_gm(tx) or a.role == "host" or (a.role == "player" and a.heroes & set(tx.pt.heroes))):
        raise EngineReject("forbidden", "only the party can drop its quest")
    if q["status"] != "active":
        raise EngineReject("not_active", "that quest is not active")
    if not q.get("optional", True):
        raise EngineReject("not_optional", "this quest cannot be skipped")
    q["status"] = "abandoned"
    tx.log("quest_abandoned", audience(q), quest=cmd.quest)
    tx.emit("quest_updated", quest=cmd.quest, status="abandoned", hero=q.get("hero"))


class GmQuestFailCmd(Cmd):
    type: Literal["gm_quest_fail"] = "gm_quest_fail"
    quest: str = Field(min_length=1, max_length=96)


def fail(tx: "Tx", qid: str, reason: str) -> None:
    q = tx.pt.quests[qid]
    q["status"] = "failed"
    tx.log("quest_failed", audience(q), quest=qid, reason=reason)
    tx.emit("quest_updated", quest=qid, status="failed", hero=q.get("hero"))


def _h_gm_fail(tx: "Tx", cmd: GmQuestFailCmd) -> None:
    require_gm(tx)
    q = tx.pt.quests.get(cmd.quest)
    if q is None or q["status"] != "active":
        raise EngineReject("not_active", "that quest is not active")
    fail(tx, cmd.quest, "gm")


def install(hooks: "Hooks") -> None:
    hooks.op_handlers["start_quest"] = _op_start_quest
    hooks.on("scene_entered", _scene_entered)
    hooks.on("moved_step", _moved_step)
    hooks.on("item_gained", _item_gained)
    hooks.on("item_used", _item_used)
    hooks.on("character_died", _character_died)
    hooks.on("object_interacted", _object_interacted)
    hooks.on("flag_set", _flag_set)
    hooks.on("quest_updated", _quest_updated)
    hooks.on("dialogue_choice", _dialogue_choice)
    hooks.on("event_fired", _event_fired)
    hooks.register_command(QuestDeliverCmd, _h_deliver)
    hooks.register_command(QuestAbandonCmd, _h_abandon)
    hooks.register_command(GmQuestFailCmd, _h_gm_fail)
