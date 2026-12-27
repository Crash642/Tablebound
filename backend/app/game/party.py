"""A question to the whole party: a line of a conversation that the heroes answer together (``DialogueNode.party``).

``any`` — everybody has their own list on their own screen (what this hero carries, knows, can do) and whoever answers
first answers for all: from there the talk is theirs. It needs nobody's turn and takes nobody's turn.
``vote`` — one decision for all, told once:
  * every living hero of the scene gives one voice, and it stays as it was given (the same answer again changes nothing,
    another one is refused);
  * until the last voice nobody sees what the others chose: the screens and the chronicle know only who has answered;
  * all agree or the larger part agrees -> that answer; the largest parts are equal -> those who argue throw the dice of
    the game (nothing is added: an argument is not a trial of a class), the highest throw decides, equal throws of the
    two sides are thrown again;
  * the answer then runs exactly once, for a hero who chose it, and leaves one entry in the chronicle.
  * a solo game, or a hero who stands there alone, decides at once.
Nobody is waited for without end: the host (or the GM) sends ``dialogue_skip_wait`` — those who have not answered drop out,
the voices already given decide; and a hero whose phone was given up answers from the computer like in every talk.

State: ``world.dialogue.active.party = {mode, heroes, ballots: {hero: options}, votes: {hero: option},
dispute?: {round, heroes, throws: {hero: total}}}`` — kept in the save, so a phone that comes back finds its list again."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field

from app.game import combat as combat_mod
from app.game import dialogue as dlg
from app.game.catalog import DialogueNode, DialogueOption
from app.game.engine import Cmd
from app.game.state import Character, EngineReject, PendingCheck
from app.game.world_ops import is_gm, require_host_or_gm

if TYPE_CHECKING:
    from app.game.engine import Hooks, Tx

THROWS = 20      # equal throws in a row before the order of the party decides (never seen with real dice)


def _speaks_for(tx: "Tx", h: str) -> bool:
    a = tx.ctx.actor
    if a.role == "system":
        return True
    if a.role == "player":
        return h in a.heroes
    return a.role == "gm" and is_gm(tx) and (tx.pt.mode == "test" or tx.pt.characters[h].controller == "pc")


def _voice(tx: "Tx", session: dict[str, Any], named: str | None) -> Character:
    p = session["party"]
    mine = [h for h in p["heroes"] if _speaks_for(tx, h)]
    if not mine or (named is not None and named not in mine):
        raise EngineReject("forbidden", "this answer is not yours to choose")
    if named is None:         # a device with one hero need not name it
        free = [h for h in mine if h not in p["votes"]] or mine
        named = session["hero"] if session["hero"] in free else free[0]
    return tx.pt.characters[named]


def choose(tx: "Tx", session: dict[str, Any], option: str, hero: str | None) -> None:
    p = session["party"]
    voice = _voice(tx, session, hero)
    ballot = p["ballots"][voice.id]
    name = dlg._named({"render": {"options": ballot}}, option)
    shown = next((o for o in ballot if o["id"] == name), None)
    if shown is None:
        raise EngineReject("unknown_option", "no such answer")
    if p["mode"] == "any":
        if not shown["available"]:
            raise EngineReject("option_unavailable", "that answer is not available")
        _decide(tx, session, name, voice, None)
        return
    before = p["votes"].get(voice.id)
    if before == name:
        return                                       # the same voice again: nothing changes
    if before is not None:
        raise EngineReject("already_voted", "your voice is already counted")
    if not shown["available"]:
        raise EngineReject("option_unavailable", "that answer is not available")
    p["votes"][voice.id] = name
    tx.log("dialogue_vote", "gm", session=session["id"], hero=voice.id, option=name)
    _count(tx, session)


def _count(tx: "Tx", session: dict[str, Any]) -> None:
    p = session["party"]
    if any(h not in p["votes"] for h in p["heroes"]):
        return
    votes = {h: p["votes"][h] for h in p["heroes"]}
    n = Counter(votes.values())
    top = [o for o, k in n.items() if k == max(n.values())]
    if len(top) == 1:
        _settled(tx, session, top[0], None, "agreed" if len(n) == 1 else "majority")
        return
    p["dispute"] = {"round": 1, "heroes": [h for h in p["heroes"] if votes[h] in top], "throws": {}}
    session["awaiting_check"] = True
    tx.log("dialogue_dispute", "all", session=session["id"], heroes=list(p["dispute"]["heroes"]))
    _throw(tx, session)


def _settled(tx: "Tx", session: dict[str, Any], option: str, winner: str | None, how: str) -> None:
    """The deed is done by one of those who wanted it: the winner of the dice, else the one who began the talk."""
    votes = session["party"]["votes"]
    chose = [h for h in session["party"]["heroes"] if votes[h] == option]
    hero = winner or (session["hero"] if session["hero"] in chose else chose[0])
    _decide(tx, session, option, tx.pt.characters[hero], how)


def _decide(tx: "Tx", session: dict[str, Any], option: str, hero: Character, how: str | None) -> None:
    d = dlg._ddef(tx, session["dialogue"])
    node: DialogueNode = next(n for n in d.nodes if n.id == session["node"])
    opt: DialogueOption = next(o for o in node.options if o.id == option)
    session.pop("party")
    session["awaiting_check"] = False
    session["hero"] = hero.id
    session["step"] += 1
    dlg._choose_inner(tx, session, d, node, opt, hero, how)


# ------------------------------------------------------------------ the dice of an argument

def _throw(tx: "Tx", session: dict[str, Any]) -> None:
    """The next of those who argue throws; the last throw decides or sends the equal ones to throw again."""
    p = session["party"]
    x = p["dispute"]
    nxt = next((h for h in x["heroes"] if h not in x["throws"]), None)
    if nxt is not None:
        ch = tx.pt.characters[nxt]
        own = combat_mod.effective_stats(tx.ctx, ch).get("luck", 0)
        combat_mod.start_check(tx, ch, "dispute", "luck", 0, -own, {"session": session["id"], "npc": session["npc"],
                                                                             "round": x["round"], "free": True})
        return
    best = max(x["throws"].values())
    first = [h for h in x["heroes"] if x["throws"][h] == best]
    if len({p["votes"][h] for h in first}) > 1 and x["round"] < THROWS:
        x.update(round=x["round"] + 1, heroes=first, throws={})
        _throw(tx, session)
        return
    _settled(tx, session, p["votes"][first[0]], first[0], "dispute")


def _thrown(tx: "Tx", pc: PendingCheck, success: bool, faces: list[int], total: int) -> None:
    session = dlg._st(tx)["active"]
    if session is None or session["id"] != pc.context.get("session") or "dispute" not in session.get("party", {}):
        return
    session["party"]["dispute"]["throws"][pc.hero] = total
    _throw(tx, session)


combat_mod.register_check_kind("dispute", _thrown)


# ------------------------------------------------------------------ nobody is waited for without end

class DialogueSkipWaitCmd(Cmd):
    type: Literal["dialogue_skip_wait"] = "dialogue_skip_wait"
    talk: str = Field(min_length=1, max_length=32)          # not «session»: the host does not speak in the talk
    step: int = Field(ge=0, le=10_000)
    heroes: list[str] | None = Field(default=None, max_length=8)      # None = everybody who has not answered


def _h_skip_wait(tx: "Tx", cmd: DialogueSkipWaitCmd) -> None:
    require_host_or_gm(tx)
    session = dlg._st(tx)["active"]
    if (session is None or session["id"] != cmd.talk or session["step"] != cmd.step or session["awaiting_check"]
            or session.get("party", {}).get("mode") != "vote"):
        raise EngineReject("stale_choice", "that choice is no longer open")
    p = session["party"]
    away = [h for h in p["heroes"] if h not in p["votes"] and (cmd.heroes is None or h in cmd.heroes)]
    if not away:
        raise EngineReject("not_awaited", "nobody of those is awaited")
    if not p["votes"]:
        raise EngineReject("nobody_voted", "nobody has chosen yet")
    p["heroes"] = [h for h in p["heroes"] if h not in away]
    tx.log("dialogue_wait_skipped", "all", session=session["id"], skipped=away)
    _count(tx, session)


# ------------------------------------------------------------------ what a screen may know

def shown(session: dict[str, Any], seats: list[str], alias: bool) -> dict[str, Any]:
    """The open question for one screen: who is asked, who has answered (never what), and the lists of ``seats`` — the
    heroes this screen speaks for, each with its own voice when it is given."""
    p = session["party"]

    def named(h: str, o: str) -> str:
        return dlg.option_alias(p["ballots"][h], o) if alias else o

    out = []
    for h in p["heroes"]:
        if h in seats:
            opts = [{**{k: v for k, v in o.items() if k != "secret_for"}, "id": named(h, o["id"])} for o in p["ballots"][h]
                    if not o.get("secret") or o.get("secret_for") == h]
            out.append({"hero": h, "options": opts, "vote": named(h, p["votes"][h]) if h in p["votes"] else None})
    return {"mode": p["mode"], "heroes": list(p["heroes"]), "voted": [h for h in p["heroes"] if h in p["votes"]], "seats": out,
            **({"dispute": list(p["dispute"]["heroes"])} if "dispute" in p else {})}


def install(hooks: "Hooks") -> None:
    hooks.register_command(DialogueSkipWaitCmd, _h_skip_wait)
