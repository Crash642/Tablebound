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
``quest_abandon``, only optional quests), ``failed`` (GM ``gm_quest_fail`` or a failed challenge). F01: neither is
allowed when it would leave no reachable ending (``ending_blocker``; refusal ``quest_required_for_ending``; a failed
challenge of such a quest opens a new try instead).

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

from app.game.catalog import FLAG_OPS, Condition, DialogueDef, EventDef, GroupDef, QuestDef, WorldObjectDef
from app.game.engine import Cmd
from app.game.narrative import keep, report
from app.game.state import Character, EngineReject
from app.game.world_ops import is_gm, living_heroes, require_gm, require_turn, safe_apply, wstate

if TYPE_CHECKING:
    from app.game.engine import EngineContext, Hooks, Tx
    from app.game.state import Playthrough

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
    keep(tx, "quest", qid, None)
    tx.pt.quests[qid] = q
    report(tx, "quest_started", audience(q), quest=qid, name=d.name, origin=origin)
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
    elif o.type == "visit" and o.area is None and tx.pt.scene is not None and _visit_scene(tx, qid, d) == tx.pt.scene:
        progress(tx, qid, f"visit:{tx.pt.scene}", None)


def _visit_scene(tx: "Tx", qid: str, d: QuestDef) -> str | None:
    """The scene a «visit» goal means: its own code (a scene or a region of a map), else the scene the author chose
    for the quest in the campaign (E3: the check read the choice, the engine did not, and the quest never ended)."""
    if d.objective.area is not None:
        return d.objective.area
    b = _binding(tx, qid)
    return b.scene if b is not None else None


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
    report(tx, "quest_progress", audience(q), quest=qid, progress=q["progress"], count=q["count"])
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
    keep(tx, "quest", qid, dict(q))
    q["status"] = "done"
    report(tx, "quest_done", audience(q), quest=qid)
    # D02: the rewards/consequences of a secret motive are logged privately; the table only sees neutral effects
    with tx.private(q.get("hero") if q.get("secret") else None):
        if d is not None and d.rewards and not q["rewarded"]:
            rcv = _receiver(tx, q, hero)
            paid = list(d.rewards)
            if not safe_apply(tx, paid, rcv, rcv, f"quest:{qid}", None, allow_end_turn=False, say=f"q:{qid}"):
                # one part that cannot run here (an area of another scene, no room for a helper) must not take the rest of
                # the reward with it for good: the quest is done and is never paid again, the key of the next door included
                tx.moment(f"q:{qid}")
                paid = [op for i, op in enumerate(d.rewards)
                        if safe_apply(tx, [op], rcv, rcv, f"quest:{qid}", None, allow_end_turn=False, say=f"q:{qid}",
                                      said=sum(o.op == "narrate" for o in d.rewards[:i]))]
            if paid:
                q["rewarded"] = True
                # S4: how many things were given (their names are in the receiving hero's own journal, like any gain)
                report(tx, "quest_rewarded", audience(q), quest=qid, hero=rcv.id if rcv else None,
                       given=sum(op.count for op in paid if op.op == "give_item"))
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
        if _visit_scene(tx, qid, d) == scene:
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


def deliver_item(tx: "Tx", ch: Character, qid: str) -> str:
    """What this hero would hand over for the quest here and now; refuses as the command does. The hero's view asks
    the same question, so the button and the server can never disagree."""
    q = visible_quest(tx, qid)
    d = _def(tx, qid)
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
    return item


def deliver_status(tx: "Tx", hero: str, qid: str) -> dict[str, Any]:
    ch = tx.pt.characters[hero]
    if not ch.alive:
        return {"allowed": False, "reason": "dead"}
    try:
        deliver_item(tx, ch, qid)
    except EngineReject as e:
        return {"allowed": False, "reason": e.code}
    return {"allowed": True, "reason": None}


def _h_deliver(tx: "Tx", cmd: QuestDeliverCmd) -> None:
    ch = require_turn(tx, cmd.hero)
    item = deliver_item(tx, ch, cmd.quest)
    q = visible_quest(tx, cmd.quest)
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
    if ending_blocker(tx.pt, tx.ctx, cmd.quest) is not None:
        raise EngineReject("quest_required_for_ending", "without this quest no ending of the story can be reached")
    q["status"] = "abandoned"
    tx.log("quest_abandoned", audience(q), quest=cmd.quest)
    tx.emit("quest_updated", quest=cmd.quest, status="abandoned", hero=q.get("hero"))


# ------------------------------------------------------------------ F01/F17: a failure must leave a reachable ending
#
# A quest may be failed (GM ``gm_quest_fail``, a failed real-world challenge) or dropped (``quest_abandon``) only if
# some ending stays reachable afterwards. The engine judges it from the pinned campaign version and the current
# state, with a conservative static rule (the full validator search works on a modelled party from the start,
# not on a live save):
#   * a quest that is failed/abandoned (or would be) is BLOCKED; so is an unfinished quest whose objective is a
#     DEAD flag, a blocked quest, or the collection / delivery / use of DEAD items only (chains);
#   * a flag is DEAD when it is false now and every op that could set it is dead;
#   * an item is DEAD (F17, re-audit of 5b9ff77) when no hero holds it, nothing lying in the world contains it
#     (a loose item or portable object not picked up, a container not emptied — on entered scenes as they are now,
#     on scenes not entered yet as the campaign places them) and every op that could give it is dead;
#   * an op (``set_flag`` true / ``give_item``) is dead when it is a reward of a blocked quest, its condition is
#     dead, or it has been spent (a once-trigger that fired, an interaction whose ops every placement already
#     granted, a quest already done). A condition is dead when it needs a blocked quest done/active, a dead flag,
#     a dead item (``has_item``) or only dead items of a group (``has_item_in_group``), or the absence of a flag
#     that is set and nothing clears. Flags no op ever sets stay as they are;
#   * an ending (terminal scene: role terminal or an outcome — victory, defeat or neutral) is reachable when a walk
#     over the transitions whose conditions are not dead leads from the current scene to it. Stats, checks and
#     fights count as possible (the GM is not overruled on an undecided fact).
# The failure is refused (``quest_required_for_ending``) only when an ending is reachable now and would not be after
# it. A campaign that authors an alternative or a defeat ending for that failure (a transition that does not need
# the quest, a key really lying in a chest, a second giver) keeps the failure allowed.
#
# The consequence model is the one the validator's search applies (validate._Model.apply_ops): a completed quest
# hands over its ``rewards``; ``give_item`` adds the item (a group gift: any member), ``set_flag`` sets / clears.
#
# E1 (0.3.3): the rule above looks at the whole world at once, so a spare key behind a one-way passage or in a chest
# nobody can open still counted. When it lets a loss through, ``app.game.prospects`` walks from the place where the
# party stands and has the last word: a loss is refused when an ending is ahead now and PROVED not to be after it.
# When the walk stops at its limit the loss is allowed and marked ``undecided`` (an open question is not a proof).

_Src = tuple[Condition, "str | None", bool]          # (condition, reward-of-quest or None, spent)


def _producers(pt: "Playthrough", ctx: "EngineContext") -> tuple[dict[str, list[_Src]], dict[str, list[_Src]], set[str]]:
    """flag -> sources that set it true; item -> sources that give it; flags some op sets false."""
    v = ctx.version
    cat = ctx.catalog
    flags: dict[str, list[_Src]] = {}
    items: dict[str, list[_Src]] = {}
    cleared: set[str] = set()
    empty = Condition()

    def gift_items(op: Any) -> list[str]:
        if op.item:
            return [op.item] if op.item in cat.defs else []
        if op.group and isinstance(cat.defs.get(op.group), GroupDef):
            return list(cat.group_members(op.group))
        return []

    def add(ops: Any, cond: Condition, reward_of: str | None = None, spent: bool = False) -> None:
        for op in ops:
            kind = getattr(op, "op", None)
            if kind in FLAG_OPS:
                if op.value:
                    flags.setdefault(op.flag, []).append((cond, reward_of, spent))
                else:
                    cleared.add(op.flag)
            elif kind == "give_item":
                for it in gift_items(op):
                    items.setdefault(it, []).append((cond, reward_of, spent))

    fired = (pt.world.get("triggers") or {}).get("fired") or {}
    for sc in v.campaign.scenes:
        for t in sc.triggers:
            add(t.ops, t.condition, spent=bool(t.once and fired.get(f"{sc.id}:{t.id}")))
    placed: dict[str, list[tuple[str, str]]] = {}          # object def -> [(scene, placement id)]
    for sc in v.campaign.scenes:
        for pl in _scene_placements(ctx, sc):
            placed.setdefault(pl.ref, []).append((sc.id, pl.id))
    for d in cat.defs.values():
        if isinstance(d, WorldObjectDef):
            for idx, it in enumerate(d.interactions):
                spots = placed.get(d.id, [])
                spent = not spots or all(_interaction_spent(pt, sid, pid, idx) for sid, pid in spots)
                add(it.ops, it.condition, spent=spent)
        elif isinstance(d, DialogueDef):
            for n in d.nodes:
                for o in n.options:
                    add(o.ops, o.condition)
                    add(o.fail_ops, o.condition)
        elif isinstance(d, QuestDef):
            add(d.rewards, empty, d.id, spent=(pt.quests.get(d.id) or {}).get("status") == "done")
        elif isinstance(d, EventDef):
            add(d.ops, empty)
    return flags, items, cleared


def _scene_placements(ctx: "EngineContext", sc: Any) -> list[Any]:
    try:
        m = ctx.map_for(sc)
    except Exception:  # noqa: BLE001 - an unpinned map has no objects to count
        m = None
    return list(m.objects if m else []) + list(sc.placements)


def _interaction_spent(pt: "Playthrough", sid: str, pid: str, idx: int) -> bool:
    ss = pt.scenes.get(sid)
    if ss is None or not ss.entered:
        return False
    obj = ss.objects.get(pid)
    return obj is None or obj.removed or idx in obj.used_ops


def _items_in_reach(pt: "Playthrough", ctx: "EngineContext") -> set[str]:
    """Items a hero holds or can still pick up / take out of something in the world (F17)."""
    cat = ctx.catalog
    out: set[str] = set()
    for c in pt.characters.values():
        if c.side == "hero":
            out.update(c.inventory)
            out.update(x for x in c.equipped.values() if x)
    for sc in ctx.version.campaign.scenes:
        ss = pt.scenes.get(sc.id)
        if ss is not None and ss.entered:
            for obj in ss.objects.values():
                if obj.removed:
                    continue
                d = cat.defs.get(obj.ref)
                if obj.kind == "loose" or (isinstance(d, WorldObjectDef) and d.portable):
                    out.add(obj.ref)
                out.update(obj.contents)
            continue
        for pl in _scene_placements(ctx, sc):
            d = cat.defs.get(pl.ref)
            if d is None:
                continue
            if d.kind in ("item", "consumable", "weapon", "gear", "tool") or getattr(d, "portable", False):
                out.add(pl.ref)
            out.update(pl.contents)
    return out


def _ending_reachable(pt: "Playthrough", ctx: "EngineContext", lost: set[str]) -> bool:
    """Forward closure of what can still come true (F17: a least fixpoint, so a cycle — a flag that needs the key
    that needs the flag — never keeps itself alive), then a walk over the transitions whose condition can hold."""
    camp = ctx.version.campaign
    cat = ctx.catalog
    terminal = {sc.id for sc in camp.scenes if sc.role == "terminal" or sc.outcome is not None}
    flag_src, item_src, cleared = _producers(pt, ctx)
    status = {qid: q.get("status") for qid, q in pt.quests.items()}
    blocked = {qid for qid, st in status.items() if st in ("failed", "abandoned")} | set(lost)
    flags = {f for f, on in pt.flags.items() if on} | {f for f in _read_flags(ctx) if f not in flag_src}
    items = _items_in_reach(pt, ctx)
    done = {qid for qid, st in status.items() if st == "done"}

    def members(gid: str | None) -> list[str]:
        return list(cat.group_members(gid)) if gid and isinstance(cat.defs.get(gid), GroupDef) else []

    def cond_ok(c: Condition) -> bool:
        if c.quest_done and c.quest_done not in done:
            return False
        if c.quest_active and c.quest_active in blocked:
            return False
        if c.flag and c.flag not in flags:
            return False
        if c.has_item and c.has_item not in items:
            return False
        if c.has_item_in_group and not any(m in items for m in members(c.has_item_in_group)):
            return False
        return not (c.flag_absent and pt.flags.get(c.flag_absent) and c.flag_absent not in cleared)

    def src_ok(src: _Src) -> bool:
        c, rq, spent = src
        return not spent and (rq is None or rq in done) and cond_ok(c)

    def objective_ok(d: QuestDef) -> bool:
        o = d.objective
        if o.type == "flag":
            return bool(o.flag) and o.flag in flags
        if o.type == "quest":
            return bool(o.target) and o.target in done
        if o.type in ("collect", "deliver", "use_item"):
            targets = ([o.target] if o.target else []) + members(o.group)
            return not targets or any(t in items for t in targets)
        return True              # fights, visits, talks, real-world challenges: undecided facts count as possible

    grew = True
    while grew:
        grew = False
        for qid, d in cat.defs.items():
            if isinstance(d, QuestDef) and qid not in done and qid not in blocked and objective_ok(d):
                done.add(qid)
                grew = True
        for flag, srcs in flag_src.items():
            if flag not in flags and any(src_ok(x) for x in srcs):
                flags.add(flag)
                grew = True
        for item, srcs in item_src.items():
            if item not in items and any(src_ok(x) for x in srcs):
                items.add(item)
                grew = True
    start = pt.scene or camp.start_scene
    if start is None:
        return True
    seen, todo = {start}, [start]
    while todo:
        cur = todo.pop()
        if cur in terminal:
            return True
        for t in camp.transitions:
            if not cond_ok(t.condition):
                continue
            for a, b in ((t.from_scene, t.to_scene), (t.to_scene, t.from_scene) if t.two_way else (None, None)):
                if a == cur and b is not None and b not in seen:
                    seen.add(b)
                    todo.append(b)
    return False


def _read_flags(ctx: "EngineContext") -> set[str]:
    """Every flag a condition or an objective reads (a flag no op ever sets stays as the GM / story leaves it:
    it is not judged impossible — the pre-F17 rule)."""
    out: set[str] = set()

    def c(cond: Condition) -> None:
        if cond.flag:
            out.add(cond.flag)

    v = ctx.version
    for t in v.campaign.transitions:
        c(t.condition)
    for sc in v.campaign.scenes:
        for t in sc.triggers:
            c(t.condition)
    for d in ctx.catalog.defs.values():
        if isinstance(d, QuestDef) and d.objective.flag:
            out.add(d.objective.flag)
        elif isinstance(d, WorldObjectDef):
            for it in d.interactions:
                c(it.condition)
        elif isinstance(d, DialogueDef):
            for st in d.starts:
                c(st.condition)
            for n in d.nodes:
                for o in n.options:
                    c(o.condition)
    return out


def ending_judgement(pt: "Playthrough", ctx: "EngineContext", qid: str) -> tuple[str | None, bool]:
    """(refusal, undecided) for losing ``qid`` (failed or abandoned): ``quest_required_for_ending`` when it leaves no
    reachable ending; undecided = the search could not finish, so the loss is allowed without a proof."""
    from app.game import prospects
    camp = ctx.version.campaign
    if pt.outcome is not None or not any(sc.role == "terminal" or sc.outcome is not None for sc in camp.scenes):
        return None, False
    if not _ending_reachable(pt, ctx, set()):
        return None, False       # nothing to protect any more: this loss does not change it
    if not _ending_reachable(pt, ctx, {qid}):
        return "quest_required_for_ending", False
    after = prospects.ending_ahead(pt, ctx, {qid})
    if after:
        return None, False
    now = prospects.ending_ahead(pt, ctx)
    if after is None or now is None:
        return None, True
    return ("quest_required_for_ending" if now else None), False


def ending_blocker(pt: "Playthrough", ctx: "EngineContext", qid: str) -> str | None:
    """``quest_required_for_ending`` when losing ``qid`` (failed or abandoned) leaves no reachable ending, else None."""
    return ending_judgement(pt, ctx, qid)[0]


def gm_fail_status(pt: "Playthrough", ctx: "EngineContext", qid: str) -> dict[str, Any]:
    """For the GM's quest list: may the GM fail it now, and if not, why (``not_active`` /
    ``quest_required_for_ending``)."""
    q = pt.quests.get(qid)
    if q is None or q.get("status") != "active":
        return {"allowed": False, "reason": "not_active"}
    return _loss_status(pt, ctx, qid)


def _loss_status(pt: "Playthrough", ctx: "EngineContext", qid: str) -> dict[str, Any]:
    reason, undecided = ending_judgement(pt, ctx, qid)
    return {"allowed": reason is None, "reason": reason, **({"undecided": True} if undecided else {})}


def abandon_status(pt: "Playthrough", ctx: "EngineContext", qid: str) -> dict[str, Any]:
    """May the party drop it now (``not_active`` / ``not_optional`` / ``quest_required_for_ending``)."""
    q = pt.quests.get(qid)
    if q is None or q.get("status") != "active":
        return {"allowed": False, "reason": "not_active"}
    if not q.get("optional", True):
        return {"allowed": False, "reason": "not_optional"}
    return _loss_status(pt, ctx, qid)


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
    if ending_blocker(tx.pt, tx.ctx, cmd.quest) is not None:
        # F01: the server refuses, whatever the client asked or confirmed
        raise EngineReject("quest_required_for_ending", "failing this quest would leave the story without an ending")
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
