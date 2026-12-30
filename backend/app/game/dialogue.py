"""Dialogue sessions (master task §4.6, M10). One contract for GM / no-GM / solo.

* Start: command ``dialogue_start {hero, npc, dialogue?, private?}`` during the hero's turn, next to a
  visible living NPC whose definition lists the dialogue (default: its first). Talking is a simple
  action: it does not end the turn. ``private`` sessions (a hero's personal conversation) can only be
  started and answered by that hero's controller.
* A node offers options. Three different things, never mixed:
    ``condition`` — availability only (stat / item / flag / quest); no roll. An option whose
                    condition names a SECRET quest is available (and visible) only to the owner of
                    that motive, and is never choosable by the GM;
    ``check``     — a risky option: a meaningful check of the session hero (needs that hero's turn,
                    ends the turn exactly once like every meaningful check). Success -> ``ops`` and
                    ``next``; failure -> ``fail_ops`` and the session ends;
    ``ops``       — consequences, run through ``world_ops.safe_apply``. An answer whose ops hand something over
                    (``remove_item``, F03) is available only while the items are carried (closed answer
                    ``needs_item``, like a missing ``has_item``); all removals of the answer are taken together.
* First valid choice wins: a choice carries ``session`` + ``step``; the step advances with every accepted
  choice, so an older/second choice (another phone, the GM, a retry) is refused as ``stale_choice``
  and only one result is ever applied.
* Who may choose (D08): the session hero's own controller; in GM mode the GM may answer a public session on
  behalf of the party. Another phone never continues or takes over a conversation. While a session is open
  the engine refuses movement, end of turn and every other action (``dialogue_active``); a risky answer's
  turn end is applied once, when the conversation closes (D32). A secret answer makes the rest of the
  conversation private to its owner (D01).
* A line with ``party`` is answered by all the heroes who stand there (``app.game.party``): by whoever answers first or
  by a vote. Op ``talk`` opens a conversation by itself (``forced``): nobody has to find the partner or stand near, and
  it is not left without an answer.
* ``universal_dialogues(catalog)`` — the reusable pool: universal, supported dialogues that no
  campaign-bound (story) NPC uses. Story dialogues never leak into it.
* Emits ``dialogue_choice(dialogue, option, hero, node, success)`` (quests, triggers listen).

State ``world.dialogue = {seq, active: {id, dialogue, node, npc, hero, private, step, awaiting_check,
render: {speaker, text, options:[{id, text, available, risky, secret, secret_for}]}} | None, history: [...]}``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field

from app.game import combat as combat_mod
from app.game.catalog import Catalog, Condition, DialogueDef, DialogueNode, DialogueOption, DialogueStart, NpcDef, OpTalk, ToolDef
from app.game.engine import Cmd, npc_talks
from app.game.state import Character, EngineReject, PendingCheck
from app.game.world_ops import condition_ok, is_gm, living_heroes, require_turn, safe_apply, wstate

if TYPE_CHECKING:
    from app.game.engine import Hooks, Tx


def universal_dialogues(catalog: Catalog) -> list[str]:
    bound: set[str] = set()
    for d in catalog.of("npc"):
        if isinstance(d, NpcDef) and d.campaign_bound:
            bound.update(d.dialogues)
    return sorted(d.id for d in catalog.of("dialogue")
                  if isinstance(d, DialogueDef) and d.universal and d.status == "supported" and d.id not in bound)


def _st(tx: "Tx") -> dict[str, Any]:
    st = wstate(tx, "dialogue")
    st.setdefault("seq", 0)
    st.setdefault("active", None)
    st.setdefault("history", [])
    st.setdefault("granted", [])     # D14: "<npc>|<dialogue>|<option>" whose consequences were applied (once)
    st.setdefault("tried", [])       # D34: "<npc>|<dialogue>|<option>|<hero>" failed risky answers
    return st


def option_alias(options: list[dict[str, Any]], option_id: str) -> str:
    """What a player's screen calls an answer: its place in the open list («~2»). The author's own names of the answers
    («win», «bad») would give a riddle away to whoever looks into the data of the page."""
    return option_id if option_id == MORE else f"~{next(i for i, o in enumerate(options, 1) if o['id'] == option_id)}"


def _named(session: dict[str, Any], option_id: str) -> str:
    """The author's name of an answer given by its place in the list now open (``option_alias``)."""
    shown = session["render"].get("options", [])
    if option_id[:1] == "~" and option_id[1:].isdigit() and 0 < int(option_id[1:]) <= len(shown):
        return str(shown[int(option_id[1:]) - 1]["id"])
    return option_id


def _grant_key(session: dict[str, Any], option_id: str) -> str:
    return f"{session['npc']}|{session['dialogue']}|{option_id}"


def _option_done(tx: "Tx", session: dict[str, Any], opt: DialogueOption) -> bool:
    """The option's one-time consequences already happened (a repeat talk gives no second reward/quest)."""
    if _grant_key(session, opt.id) in _st(tx)["granted"]:
        return True
    starts = [op.quest for op in opt.ops if getattr(op, "op", None) == "start_quest"]
    return bool(starts) and all(q in tx.pt.quests for q in starts) and len(starts) == len(
        [op for op in opt.ops if getattr(op, "op", None) not in ("narrate",)])


def _option_tried(tx: "Tx", session: dict[str, Any], opt: DialogueOption, hero: Character) -> bool:
    return f"{_grant_key(session, opt.id)}|{hero.id}" in _st(tx)["tried"]


def _aud(session: dict[str, Any]) -> str:
    return f"hero:{session['hero']}" if session["private"] else "all"


def _ddef(tx: "Tx", did: str) -> DialogueDef:
    d = tx.ctx.catalog.defs.get(did)
    if not isinstance(d, DialogueDef):
        raise EngineReject("bad_reference", f"{did} is not a pinned dialogue")
    return d


def _secret_owner(tx: "Tx", opt: DialogueOption | DialogueStart) -> str | None:
    """The hero owning a secret quest named by the condition of an option or of an opening line (None = no secret)."""
    for qid in (opt.condition.quest_active, opt.condition.quest_done):
        if qid:
            q = tx.pt.quests.get(qid)
            d = tx.ctx.catalog.defs.get(qid)
            if (q is not None and q.get("secret")) or (q is None and getattr(d, "secret", False)):
                return (q or {}).get("hero") or "?"
    return None


def _available(tx: "Tx", opt: DialogueOption, hero: Character) -> bool:
    owner = _secret_owner(tx, opt)
    if owner is not None and owner != hero.id:
        return False
    return condition_ok(tx, opt.condition, hero)


def unmet_reason(tx: "Tx", cond: Any, hero: Character) -> dict[str, Any] | None:
    """U07: why a condition is not met, in terms the player may know (server-side, from the rules).

    A required item is named (it is a thing of the world the hero can learn about), a stat names its threshold, a
    quest is named only when the party already knows it (started and not a secret of someone else); a flag — a
    hidden state of the world — gives only the neutral «not yet». None = the condition holds."""
    from app.game.world_ops import condition_ok as _ok
    if _ok(tx, cond, hero):
        return None

    def named(ref: str | None) -> str | None:
        d = tx.ctx.catalog.defs.get(ref or "")
        return d.name if d is not None else None

    def quest_known(qid: str) -> bool:
        q = tx.pt.quests.get(qid)
        return q is not None and (not q.get("secret") or q.get("hero") == hero.id)

    if cond.has_item and not _ok(tx, type(cond)(has_item=cond.has_item), hero):
        return {"code": "needs_item", "item": named(cond.has_item)}
    if cond.has_item_in_group and not _ok(tx, type(cond)(has_item_in_group=cond.has_item_in_group), hero):
        return {"code": "needs_item_kind"}
    for stat, need in (cond.stat_at_least or {}).items():
        if not _ok(tx, type(cond)(stat_at_least={stat: need}), hero):
            return {"code": "needs_stat", "stat": stat, "value": need}
    if cond.quest_active and not _ok(tx, type(cond)(quest_active=cond.quest_active), hero):
        return ({"code": "needs_quest_active", "quest": named(cond.quest_active)} if quest_known(cond.quest_active)
                else {"code": "not_yet"})
    if cond.quest_done and not _ok(tx, type(cond)(quest_done=cond.quest_done), hero):
        return ({"code": "needs_quest_done", "quest": named(cond.quest_done)} if quest_known(cond.quest_done)
                else {"code": "not_yet"})
    if cond.flag_absent and tx.pt.flags.get(cond.flag_absent, False):
        return {"code": "no_longer"}       # the moment for this has passed (the world changed)
    return {"code": "not_yet"}


def _removal_unmet(tx: "Tx", session: dict[str, Any], opt: DialogueOption, hero: Character) -> dict[str, Any] | None:
    """F03: an answer that hands something over (``remove_item``) is open only while the speaking hero (or the party,
    ``from: party``) carries all of it — the same closed answer as a missing ``has_item``. An answer whose one-time
    consequences already happened takes nothing again, so it needs nothing."""
    from app.game.effects import plan_removals
    if not any(getattr(op, "op", None) == "remove_item" for op in opt.ops) or _option_done(tx, session, opt):
        return None
    _, missing = plan_removals(tx, list(opt.ops), hero)
    if missing is None:
        return None
    d = tx.ctx.catalog.defs.get(missing.split(":", 1)[1])
    return {"code": "needs_item", "item": d.name if d is not None else None}


MORE = "@more"      # the server's own option (an author's id has no "@"): back to what else can be done here


def _opening(tx: "Tx", d: DialogueDef, hero: Character, private: bool) -> DialogueStart | None:
    """The first of ``starts`` whose condition holds. A line that names a SECRET quest speaks of its owner's motive: it
    opens for the owner alone and only in private — the rule of the secret answers (D01)."""
    for s in d.starts:
        owner = _secret_owner(tx, s)
        if (owner is None or (private and owner == hero.id)) and condition_ok(tx, s.condition, hero):
            return s
    return None


def _start_node(tx: "Tx", d: DialogueDef, hero: Character, private: bool) -> str:
    """The node a conversation opens with now: the first of ``starts`` whose condition holds, else ``start``."""
    s = _opening(tx, d, hero, private)
    return s.node if s is not None else d.start


def _is_exit(o: DialogueOption) -> bool:
    """An answer that only closes the conversation («To the map», «Farewell»)."""
    return not o.ops and o.check is None and o.next is None


def _further(tx: "Tx", session: dict[str, Any]) -> bool:
    """U1: from the first node, can this hero still do anything or hear anything new (judged on the state as it is now)?
    An answer that only leads on is worth staying for when it opens a line not heard in this talk or leads to such an
    answer: a way that only goes round what was said and taken kept the window open for ever (A12)."""
    d = _ddef(tx, session["dialogue"])
    hero = tx.pt.characters[session["hero"]]
    nodes = {n.id: n for n in d.nodes}
    heard = {session["node"], *session.get("heard", ())}
    ways, passed = [_start_node(tx, d, hero, session["private"])], set()
    while ways:
        nid = ways.pop()
        if nid in passed:
            continue
        passed.add(nid)
        for o in nodes[nid].options:
            if (_is_exit(o) or not _available(tx, o, hero) or _removal_unmet(tx, session, o, hero) is not None
                    or not (session["private"] or _secret_owner(tx, o) is None)):
                continue
            if o.check is not None:
                if not _option_tried(tx, session, o, hero):
                    return True
            elif o.ops and not _option_done(tx, session, o):
                return True
            elif o.next is not None:
                if o.next not in heard:
                    return True
                ways.append(o.next)
    return False


def _may_go_on(tx: "Tx", session: dict[str, Any]) -> bool:
    """The same hero may lawfully go on here and now: their turn is not spent and the partner is still beside them."""
    pt, hero = tx.pt, tx.pt.characters[session["hero"]]
    npc = pt.characters.get(session["npc"])
    return (pt.turn.side == "heroes" and pt.turn.active == hero.id and not pt.turn.acted and not tx.end_turn_requested
            and pt.pending is None and pt.outcome is None and hero.alive
            and npc is not None and npc.alive and tx.in_scene(npc) and npc_talks(pt, npc.id)
            and tx.distance(hero.pos.cell(), npc.pos.cell()) <= 1)


def _foes(tx: "Tx") -> int:
    return sum(1 for e in tx.pt.enemies() if e.alive and tx.in_scene(e))


def _go_on(tx: "Tx", session: dict[str, Any]) -> None:
    """Back to the first words in the same window. Nothing is chosen for the player and what was said is not said again; but the
    answer may have changed what the talk begins with, and new words are a line like any other: with their voice and their show."""
    heard = {session["node"], *session.get("heard", ())}
    session["node"] = _start_node(tx, _ddef(tx, session["dialogue"]), tx.pt.characters[session["hero"]], session["private"])
    _render(tx, session)
    if again := session["node"] in heard:
        session["render"]["audio"] = None
    session["again"] = again
    tx.log("dialogue_node", _aud(session), session=session["id"], node=session["node"], **({"again": True} if again else {}))


def _render(tx: "Tx", session: dict[str, Any]) -> None:
    d = _ddef(tx, session["dialogue"])
    node = next(n for n in d.nodes if n.id == session["node"])
    session["heard"] = [*(n for n in session.get("heard", ()) if n != node.id), node.id]       # the last heard comes last
    session["play"], session["again"] = tx.play_id(), False      # this line, this time (a voice sounds once for it)
    hero = tx.pt.characters[session["hero"]]
    group = _answering(tx, session, node)
    session.pop("party", None)
    if group is not None:
        session["party"] = {"mode": node.party, "heroes": [h.id for h in group], "votes": {},
                            "ballots": {h.id: _answers(tx, session, node, h) for h in group}}
    session["render"] = {
        "speaker": node.speaker, "text": node.text, "audio": node.audio,
        **({"aside": node.aside.text} if node.aside is not None and condition_ok(tx, node.aside.condition, hero) else {}),
        "options": _answers(tx, session, node, hero),
        **({"own": True} if node.own else {}),
    }
    if node.id != _start_node(tx, d, hero, session["private"]) and all(_is_exit(o) for o in node.options) and _further(tx, session):
        # U1: the outcome was the last word of this branch, but the hero can still do something here
        if _may_go_on(tx, session):
            session["render"]["options"].append({          # last: the author's own answers keep their order
                "id": MORE, "text": "Продолжить взаимодействие", "available": True, "risky": False, "done": False,
                "tried": False, "reason": None, "secret": False, "secret_for": None, "more": True})
        elif tx.pt.turn.acted:
            session["render"]["later"] = True       # the turn is spent: the rest waits for the next opportunity


def _answering(tx: "Tx", session: dict[str, Any], node: DialogueNode) -> list[Character] | None:
    """The heroes who answer this line together; None = the speaking hero alone (a lone hero, a private talk, and a
    decision for all when one player leads the whole party)."""
    if node.party is None or session["private"]:
        return None
    heroes = living_heroes(tx, tx.pt.scene)
    return None if len(heroes) < 2 or (node.party == "vote" and tx.pt.mode == "solo") else heroes


def _answers(tx: "Tx", session: dict[str, Any], node: DialogueNode, hero: Character) -> list[dict[str, Any]]:
    """The answers of a line as ``hero`` sees them: open, closed and why."""
    t = tx.pt.turn

    def held(o: DialogueOption) -> dict[str, Any] | None:
        """What stops every answer or this one right now, exactly as ``_h_choose`` / ``_choose_inner`` judge it."""
        if not hero.alive:
            return {"code": "fallen"}
        if o.check is not None and node.party is None and (t.side != "heroes" or t.active != hero.id or t.acted):
            return {"code": "turn_spent"}      # one risky deed a turn: the next one waits for the hero's next turn
        return None

    def why(o: DialogueOption) -> dict[str, Any] | None:
        owner = _secret_owner(tx, o)
        if owner is not None and owner != hero.id:
            return {"code": "not_yet"}
        if o.check is not None and _option_tried(tx, session, o, hero):
            return {"code": "tried"}
        return unmet_reason(tx, o.condition, hero) or _removal_unmet(tx, session, o, hero) or held(o)

    return [{"id": o.id, "text": o.text,
             "available": _available(tx, o, hero) and not (o.check is not None and _option_tried(tx, session, o, hero))
             and _removal_unmet(tx, session, o, hero) is None and held(o) is None,
             "risky": o.check is not None, "done": bool(o.ops) and not o.page and _option_done(tx, session, o),
             "tried": o.check is not None and _option_tried(tx, session, o, hero),
             # §2.1: before a meaningful check the player sees which stat and how hard (never the target number
             # of a hidden roll — the difficulty name is the rule's own public word)
             **({"stat": o.check.stat, "difficulty": o.check.difficulty} if o.check is not None else {}),
             "reason": why(o),
             "secret": _secret_owner(tx, o) is not None, "secret_for": _secret_owner(tx, o)}
            for o in node.options if tx.pt.campaign_id != "witches_spoon"
            or not session["dialogue"].startswith("sp.dlg.") or _available(tx, o, hero)]


def _end(tx: "Tx", session: dict[str, Any], reason: str) -> None:
    st = _st(tx)
    st["active"] = None
    st["history"].append({"id": session["id"], "dialogue": session["dialogue"], "end": reason})
    t = tx.pt.turn
    # U1: the turn was spent here and something is still open — said once, without naming what
    later = reason != "left" and t.acted and t.active == session["hero"] and _further(tx, session)
    tx.log("dialogue_ended", _aud(session), session=session["id"], reason=reason, **({"later": True} if later else {}))
    if t.acted and t.active == session["hero"]:
        tx.end_turn_requested = True      # the risky answer's turn end, deferred until the conversation closed


def _advance(tx: "Tx", session: dict[str, Any], nxt: str | None, *, go_on: bool = False) -> None:
    """``go_on``: the answer did something and named no further node — the talk stays open while more can be done."""
    if nxt is None:
        if go_on and _may_go_on(tx, session) and _further(tx, session):
            _go_on(tx, session)
        else:
            _end(tx, session, "finished")
        return
    session["node"] = nxt
    _render(tx, session)
    tx.log("dialogue_node", _aud(session), session=session["id"], node=nxt)


# ------------------------------------------------------------------ commands

class DialogueStartCmd(Cmd):
    type: Literal["dialogue_start"] = "dialogue_start"
    hero: str
    npc: str
    dialogue: str | None = None
    private: bool = False


def _h_start(tx: "Tx", cmd: DialogueStartCmd) -> None:
    ch = require_turn(tx, cmd.hero)
    if cmd.private and tx.ctx.actor.role != "player" and tx.ctx.actor.role != "system":
        raise EngineReject("forbidden", "a private conversation is started by the hero's own player")
    st = _st(tx)
    if st["active"] is not None:
        raise EngineReject("dialogue_active", "a conversation is already going on")
    npc = tx.pt.characters.get(cmd.npc)
    if npc is None or npc.side != "npc" or not npc.alive or not tx.in_scene(npc) or tx.is_secret_char(npc):
        raise EngineReject("unknown_target", "nobody to talk to")
    if tx.distance(ch.pos.cell(), npc.pos.cell()) > 1:
        raise EngineReject("too_far", "step closer to talk")
    nd = tx.ctx.catalog.defs.get(npc.ref)
    options = list(nd.dialogues) if isinstance(nd, NpcDef) else []
    if not npc_talks(tx.pt, npc.id):
        options = []
    did = cmd.dialogue or (options[0] if options else None)
    if did is None or did not in options:
        raise EngineReject("no_dialogue", "this character has nothing to say about that")
    d = _ddef(tx, did)
    if cmd.private and (any(n.party for n in d.nodes) or tx.pt.campaign_id == "witches_spoon" and did in (
        "sp.dlg.c6.girl", "sp.dlg.c1.table", "sp.dlg.c3.door", "sp.dlg.c8.pool", "sp.dlg.c8.knot"
    )):
        raise EngineReject("forbidden", "this scene is shared by the whole party")
    own = _opening(tx, d, ch, tx.ctx.actor.role in ("player", "system"))
    private = cmd.private or (own is not None and _secret_owner(tx, own) is not None)    # the whole talk is its owner's
    _begin(tx, d, npc, ch, private)


def _begin(tx: "Tx", d: DialogueDef, npc: Character, ch: Character, private: bool, **more: Any) -> None:
    st = _st(tx)
    st["seq"] += 1
    session = {"id": f"dlg-{st['seq']}", "dialogue": d.id, "node": _start_node(tx, d, ch, private), "npc": npc.id,
               "hero": ch.id, "private": private, "step": 0, "awaiting_check": False, "render": {}, **more}
    _render(tx, session)
    st["active"] = session
    tx.log("dialogue_started", _aud(session), session=session["id"], dialogue=d.id, npc=npc.id, hero=ch.id)


def _op_talk(tx: "Tx", op: OpTalk, source: Character | None, primary: Character | None, origin: str) -> None:
    """Op ``talk``: the event itself speaks to the party. A partner who cannot talk now or a conversation that is still
    going on leaves everything as it is (the NPC may be spoken to as usual later)."""
    npc = tx.pt.characters.get(f"{tx.pt.scene}.{op.npc}")
    heroes = living_heroes(tx, tx.pt.scene)
    nd = tx.ctx.catalog.defs.get(npc.ref) if npc is not None else None
    if (_st(tx)["active"] is not None or not heroes or npc is None or not npc.alive or not tx.in_scene(npc)
            or not npc_talks(tx.pt, npc.id) or not isinstance(nd, NpcDef) or not nd.dialogues):
        tx.log("world_refused", "gm", origin=origin, reason=f"talk:{op.npc}")
        return
    _begin(tx, _ddef(tx, nd.dialogues[0]), npc, source if source in heroes else heroes[0], False, forced=True)


class DialogueChooseCmd(Cmd):
    type: Literal["dialogue_choose"] = "dialogue_choose"
    session: str = Field(min_length=1, max_length=32)
    step: int = Field(ge=0, le=10_000)
    option: str = Field(min_length=1, max_length=32)
    hero: str | None = None        # who of the device's heroes answers a question to the whole party (app.game.party)


def _gm_plays(tx: "Tx", session: dict[str, Any]) -> bool:
    """S2: the speaking hero has no phone and is played by the GM at the computer: the GM speaks as its player, also in
    a private talk its lost phone had opened — otherwise nobody could answer or leave it and the party would stand."""
    return tx.ctx.actor.role == "gm" and is_gm(tx) and tx.pt.characters[session["hero"]].controller == "pc"


def _may_choose(tx: "Tx", session: dict[str, Any], secret: bool) -> None:
    a = tx.ctx.actor
    if a.role == "system" or _gm_plays(tx, session):
        return
    if a.role == "player":
        if session["hero"] in a.heroes:     # D08: answered by the speaking hero's own device, never taken over
            return
    elif a.role == "gm" and is_gm(tx) and not session["private"] and not secret and not session["render"].get("own"):
        return
    raise EngineReject("forbidden", "this answer is not yours to choose")


def _h_choose(tx: "Tx", cmd: DialogueChooseCmd) -> None:
    session = _st(tx)["active"]
    if session is None or session["id"] != cmd.session or session["step"] != cmd.step or session["awaiting_check"]:
        raise EngineReject("stale_choice", "that choice is no longer open")
    if "party" in session:
        from app.game import party
        party.choose(tx, session, cmd.option, cmd.hero)
        return
    cmd = cmd.model_copy(update={"option": _named(session, cmd.option)})
    if cmd.option == MORE:
        if not any(o["id"] == MORE for o in session["render"].get("options", [])):
            raise EngineReject("unknown_option", "no such answer")
        _may_choose(tx, session, False)
        if not _may_go_on(tx, session):
            raise EngineReject("option_unavailable", "that answer is not available")
        session["step"] += 1
        with tx.private(session["hero"] if session["private"] else None):
            _go_on(tx, session)
        return
    d = _ddef(tx, session["dialogue"])
    node = next(n for n in d.nodes if n.id == session["node"])
    opt = next((o for o in node.options if o.id == cmd.option), None)
    if opt is None:
        raise EngineReject("unknown_option", "no such answer")
    secret = _secret_owner(tx, opt) is not None
    if secret and _secret_owner(tx, opt) != session["hero"]:
        raise EngineReject("unknown_option", "no such answer")        # never confirm someone else's secret
    _may_choose(tx, session, secret)
    hero = tx.pt.characters[session["hero"]]
    if not hero.alive:
        raise EngineReject("dead", "the hero cannot answer")
    if not _available(tx, opt, hero) or _removal_unmet(tx, session, opt, hero) is not None:
        raise EngineReject("option_unavailable", "that answer is not available")
    if opt.check is not None and _option_tried(tx, session, opt, hero):
        raise EngineReject("already_tried", "this hero already tried that with this character")
    session["step"] += 1
    if secret and not session["private"]:
        # D01: from a secret answer on, the conversation is the motive owner's own: the rest of the table only
        # learns that it goes on in private (never the answer, the next node, a check or a reward)
        session["private"] = True
        session["privatized"] = True
    # P1: privacy belongs to the SESSION, not to the answer: once private (a personal conversation or after a
    # secret answer), every later node, ordinary answer, check, effect and reward stays the owner's own; the table
    # only sees neutral world consequences (no cause/source/option/check numbers)
    with tx.private(hero.id if session["private"] else None):
        _choose_inner(tx, session, d, node, opt, hero)


def _choose_inner(tx: "Tx", session: dict[str, Any], d: DialogueDef, node: DialogueNode, opt: DialogueOption,
                  hero: Character, how: str | None = None) -> None:
    """``how`` a decision of the whole party was made (agreed, majority, dispute); None: one hero answers."""
    tx.log("dialogue_choice", _aud(session), session=session["id"], node=node.id, option=opt.id, hero=hero.id,
           by=tx.ctx.actor.role, npc=session["npc"], text=opt.text,      # S4: the chronicle keeps what was decided
           **({"party": how} if how else {}),
           # «To the map» is not a decision, nor is the only «Go on» of a line that has nothing else to say
           **({"exit": True} if _is_exit(opt) or opt.page or (len(node.options) == 1 and not opt.ops and opt.check is None) else {}))
    if opt.check is not None:
        t = tx.pt.turn
        if node.party is None and (t.side != "heroes" or t.active != hero.id or t.acted):
            raise EngineReject("not_your_turn", "a risky answer needs the hero's turn")
        bonus = 0
        if opt.check.tool_group:
            from app.game.engine import _held_from_group
            tool = _held_from_group(tx, hero, opt.check.tool_group)
            if tool is None and opt.check.tool_required:
                raise EngineReject("needs_tool", "you need a suitable tool")
            td = tx.ctx.catalog.defs.get(tool or "")
            bonus = td.bonus if isinstance(td, ToolDef) else 0
        session["awaiting_check"] = True
        secret_owner = hero.id if session["private"] else None
        combat_mod.start_check(tx, hero, "dialogue", opt.check.stat, tx.ctx.ruleset.target(opt.check.difficulty),
                               bonus, {"session": session["id"], "node": node.id, "option": opt.id, "npc": session["npc"],
                                       **({"free": True} if node.party is not None else {}),
                                       **({"private": secret_owner} if secret_owner else {})})
        return
    foes = _foes(tx)
    _grant(tx, session, opt, hero, f"dialogue:{d.id}:{opt.id}")
    tx.emit("dialogue_choice", dialogue=d.id, option=opt.id, hero=hero.id, node=node.id, success=True)
    if _st(tx)["active"] is session:
        _advance(tx, session, opt.next, go_on=bool(opt.ops) and _foes(tx) <= foes)   # a fight has begun: no small talk


def _grant(tx: "Tx", session: dict[str, Any], opt: DialogueOption, hero: Character, origin: str) -> None:
    """Apply an answer's consequences once per NPC instance + dialogue + answer for the party (D14)."""
    if not opt.ops:
        return
    st = _st(tx)
    key = _grant_key(session, opt.id)
    if key in st["granted"] or _option_done(tx, session, opt):
        tx.log("dialogue_already_done", _aud(session), session=session["id"], option=opt.id, hero=hero.id)
        return
    if safe_apply(tx, list(opt.ops), hero, hero, origin, say=f"o:{session['dialogue']}#{session['node']}/{opt.id}"):
        st["granted"].append(key)


def _check_cont(tx: "Tx", pc: PendingCheck, success: bool, faces: list[int], total: int) -> None:
    session = _st(tx)["active"]
    if session is None or session["id"] != pc.context.get("session"):
        return
    session["awaiting_check"] = False
    d = _ddef(tx, session["dialogue"])
    node = next(n for n in d.nodes if n.id == pc.context["node"])
    opt = next(o for o in node.options if o.id == pc.context["option"])
    hero = tx.pt.characters[session["hero"]]
    with tx.private(pc.context.get("private")):
        if success:
            _grant(tx, session, opt, hero, f"dialogue:{d.id}:{opt.id}")
        else:
            _st(tx)["tried"].append(f"{_grant_key(session, opt.id)}|{hero.id}")
            if opt.fail_ops:
                safe_apply(tx, list(opt.fail_ops), hero, hero, f"dialogue:{d.id}:{opt.id}:fail",
                           say=f"o:{d.id}#{node.id}/{opt.id}!")
        tx.emit("dialogue_choice", dialogue=d.id, option=opt.id, hero=hero.id, node=node.id, success=success)
        if node.party is None:            # a question to everybody was nobody's turn
            tx.request_end_turn(hero.id)  # the check has spent the turn before the next node is drawn (U1: no second act)
        if _st(tx)["active"] is session:
            if success:
                _advance(tx, session, opt.next)
            elif opt.fail_next is not None:
                _advance(tx, session, opt.fail_next)     # U32: the NPC reacts to the failure; the talk goes on
            else:
                _end(tx, session, "check_failed")


combat_mod.register_check_kind("dialogue", _check_cont)


class DialogueLeaveCmd(Cmd):
    type: Literal["dialogue_leave"] = "dialogue_leave"
    session: str = Field(min_length=1, max_length=32)


def _h_leave(tx: "Tx", cmd: DialogueLeaveCmd) -> None:
    session = _st(tx)["active"]
    if session is None or session["id"] != cmd.session or session["awaiting_check"]:
        raise EngineReject("stale_choice", "that conversation is not open")
    if (session.get("forced") and _answerable(session)) or session.get("party", {}).get("votes"):
        raise EngineReject("answer_needed", "the party has to answer first")
    a = tx.ctx.actor
    if not (a.role == "system" or (a.role == "player" and session["hero"] in a.heroes) or _gm_plays(tx, session)
            or (a.role == "gm" and is_gm(tx) and not session["private"])):
        raise EngineReject("forbidden", "only the speaking hero's player can leave this conversation")
    _end(tx, session, "left")


def _answerable(session: dict[str, Any]) -> bool:
    """Somebody has an open answer to the present line. A talk that an event has begun goes on to its own end at every
    line of it, a page between two questions included; only a line that nobody can answer may be closed."""
    lists = session["party"]["ballots"].values() if "party" in session else [session["render"].get("options", [])]
    return any(o["available"] for ballot in lists for o in ballot)


def _line_for_the_next(tx: "Tx", session: dict[str, Any]) -> DialogueNode:
    """The line a talk of the event goes on from when the one who spoke is gone. A page is simply read on. A line with a
    choice of its own is where only the fallen one had come to (their «shall I?»): the next hero never said that, so the
    talk goes back to the question that was put to everybody. What a vote has decided stays decided."""
    nodes = {n.id: n for n in _ddef(tx, session["dialogue"]).nodes}
    node = nodes[session["node"]]
    page = all(o.check is None and (o.page or not o.ops) for o in node.options) and len(node.options) <= 1
    if "party" in session or page:
        return node
    asked = next((nodes[n] for n in reversed(session.get("heard", ())) if n in nodes and nodes[n].party), node)
    return asked if asked.party == "any" else node


def close_fallen(tx: "Tx") -> None:
    """A13: the speaking hero has fallen — by an answer, by what it set off or by the GM's hand: nobody can answer any
    more, so the talk ends at once and the others go on without the fallen player's phone. A line that nobody had time
    to read goes to the same audience as a narration (a private one stays with its owner)."""
    session = _st(tx)["active"] if "dialogue" in tx.pt.world else None
    if session is None or session["awaiting_check"] or tx.pt.characters[session["hero"]].alive:
        return
    left = living_heroes(tx, tx.pt.scene)
    if ("party" in session or (session.get("forced") and not session["private"])) and left:
        # the question was to everybody, or the event waits for an answer: the living give it
        node = _line_for_the_next(tx, session)
        session["hero"], session["node"] = left[0].id, node.id
        session["step"] += 1
        _render(tx, session)
        if node.aside is not None and node.aside.condition == Condition():      # it was said to the one who asked
            session["render"].pop("aside", None)
        return
    if any(e.kind == "dialogue_node" and e.data.get("session") == session["id"] for e in tx.logs):
        r = session["render"]
        tx.log("narrate", _aud(session), text_id=session["node"], text=r["text"], speaker=r["speaker"],
               **({"audio": r["audio"]} if r.get("audio") and not session["private"] else {}))
    _end(tx, session, "fallen")


def _on_outcome(tx: "Tx", outcome: str, **_: Any) -> None:
    """The game ended in the middle of a conversation (the last hero fell by the consequences of an answer): nobody can
    answer or leave any more (``game_over``), so the conversation ends with the game instead of staying on screen."""
    session = _st(tx)["active"]
    if session is not None:
        _end(tx, session, "game_over")


def install(hooks: "Hooks") -> None:
    hooks.on("outcome", _on_outcome)
    hooks.op_handlers["talk"] = _op_talk
    hooks.register_command(DialogueStartCmd, _h_start)
    hooks.register_command(DialogueChooseCmd, _h_choose)
    hooks.register_command(DialogueLeaveCmd, _h_leave)
