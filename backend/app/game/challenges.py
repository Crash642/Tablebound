"""Real-world challenges (master task §4.5 last paragraph, M13).

A quest whose objective type is ``real_world`` asks the performer for a simple, safe, voluntary action at
the physical table (``objective.instruction``). No camera / microphone / recording: a human judges.

Judges (fixed when the challenge opens):
  * GM present (mode gm / editor test) -> the GM alone;
  * otherwise the OTHER living heroes' controllers (the performer never judges themself in a group):
    2 heroes -> the other one; 3+ heroes -> simple majority of the others; a tie -> neutral (no penalty);
  * a single hero without GM -> only if the quest allows self-confirmation
    (``objective.self_confirm`` — REQUESTED field, absent in catalog.Objective today, so read with
    ``getattr(..., False)``); otherwise the challenge/quest is not assigned at all.
Outcomes, each applied exactly once (``applied``):
  passed  -> one progress step of the quest (its reward then runs once in quests.py);
  failed  -> the quest fails (no extra penalty op exists in the contract) — unless failing it would leave no
             reachable ending (F01, quests.ending_blocker): then a new challenge opens for the same performer;
  neutral -> tie, closed without votes, or nothing decided: no effect;
  refused -> the performer voluntarily declines: neutral, never a penalty.
Commands:
  ``challenge_vote {challenge, judge?, verdict}`` — judge = hero id of the voting controller (None = GM);
     a repeated identical vote is a no-op, a changed vote is refused (votes are idempotent per voter);
  ``challenge_refuse {challenge}`` — the performer's controller;
  ``challenge_close {challenge}`` — host / GM: decide on the votes cast so far (a disconnected judge never
     blocks forever); no votes -> neutral.
Privacy: the instruction is shown to the performer and the judges only (``world_view_fragments``);
the quest itself (possibly a secret motive) is never shown to judges; logs of a secret quest's challenge
go to the performer only, votes are GM-only.
State: ``world.challenges = {seq, items: {id: {id, quest, performer, instruction, judges, self_confirm,
votes, status, applied}}}``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field

from app.game.catalog import QuestDef
from app.game.engine import Cmd
from app.game.state import EngineReject
from app.game.world_ops import is_gm, require_host_or_gm, wstate

if TYPE_CHECKING:
    from app.game.engine import Hooks, Tx


def self_confirm_allowed(d: QuestDef) -> bool:
    return bool(getattr(d.objective, "self_confirm", False))


def _judges(tx: "Tx", performer: str) -> list[str]:
    if tx.pt.mode in ("gm", "test"):
        return ["gm"]
    return [h.id for h in tx.pt.hero_chars() if h.alive and h.id != performer]


def assign_refusal(tx: "Tx", d: QuestDef, performer: str | None) -> str | None:
    if performer is None:
        return "no_performer"
    if not _judges(tx, performer) and not self_confirm_allowed(d):
        return "no_judge"
    return None


def _st(tx: "Tx") -> dict[str, Any]:
    st = wstate(tx, "challenges")
    st.setdefault("seq", 0)
    st.setdefault("items", {})
    return st


def _aud(tx: "Tx", c: dict[str, Any]) -> str:
    q = tx.pt.quests.get(c["quest"], {})
    return f"hero:{c['performer']}" if q.get("secret") else "all"


def open_challenge(tx: "Tx", qid: str, d: QuestDef, performer: str) -> str:
    st = _st(tx)
    st["seq"] += 1
    cid = f"ch-{st['seq']}"
    judges = _judges(tx, performer)
    c = {"id": cid, "quest": qid, "performer": performer, "instruction": d.objective.instruction,
         "judges": judges, "self_confirm": not judges, "votes": {}, "status": "open", "applied": False}
    st["items"][cid] = c
    tx.log("challenge_opened", _aud(tx, c), challenge=cid, performer=performer, judges=list(judges))
    return cid


def _get(tx: "Tx", cid: str) -> dict[str, Any]:
    c = _st(tx)["items"].get(cid)
    if c is None:
        raise EngineReject("unknown_challenge", "no such challenge")
    if c["status"] != "open":
        raise EngineReject("challenge_closed", "that challenge is already decided")
    return c


def _resolve(tx: "Tx", c: dict[str, Any], outcome: str) -> None:
    if c["applied"]:
        return
    c["applied"] = True
    c["status"] = outcome
    tx.log("challenge_resolved", _aud(tx, c), challenge=c["id"], outcome=outcome)
    from app.game import quests
    if outcome == "passed":
        quests.progress(tx, c["quest"], f"challenge:{c['id']}", c["performer"])
    elif outcome == "failed" and tx.pt.quests.get(c["quest"], {}).get("status") == "active":
        d = tx.ctx.catalog.defs.get(c["quest"])
        if quests.ending_blocker(tx.pt, tx.ctx, c["quest"]) is not None and isinstance(d, QuestDef):
            # F01: the story cannot go on without this quest — the failed try is spent, a new one opens
            tx.log("quest_fail_refused", "gm", quest=c["quest"], reason="quest_required_for_ending")
            open_challenge(tx, c["quest"], d, c["performer"])
        else:
            quests.fail(tx, c["quest"], "challenge")
    tx.emit("challenge_resolved", challenge=c["id"], quest=c["quest"], outcome=outcome)


def _tally(c: dict[str, Any], final: bool) -> str | None:
    n = 1 if c["self_confirm"] else len(c["judges"])
    yes = sum(1 for v in c["votes"].values() if v)
    no = sum(1 for v in c["votes"].values() if not v)
    if final:
        n = yes + no
        if n == 0:
            return "neutral"
    if yes * 2 > n:
        return "passed"
    if no * 2 > n:
        return "failed"
    if yes + no >= n:
        return "neutral"
    return None


class ChallengeVoteCmd(Cmd):
    type: Literal["challenge_vote"] = "challenge_vote"
    challenge: str = Field(min_length=1, max_length=32)
    judge: str | None = None          # hero id of the voting controller; None = the GM
    verdict: bool


def _h_vote(tx: "Tx", cmd: ChallengeVoteCmd) -> None:
    c = _get(tx, cmd.challenge)
    a = tx.ctx.actor
    if cmd.judge is None:
        if not (a.role in ("gm", "system") and is_gm(tx)) or "gm" not in c["judges"]:
            raise EngineReject("not_a_judge", "you do not judge this challenge")
        voter = "gm"
    else:
        allowed = c["judges"] if not c["self_confirm"] else [c["performer"]]
        if cmd.judge not in allowed or (a.role != "system" and not (a.role == "player" and cmd.judge in a.heroes)):
            raise EngineReject("not_a_judge", "you do not judge this challenge")
        voter = cmd.judge
    prev = c["votes"].get(voter)
    if prev is not None:
        if prev == cmd.verdict:
            return                                    # idempotent repeat: nothing changes
        raise EngineReject("already_voted", "your vote is already counted")
    c["votes"][voter] = cmd.verdict
    tx.log("challenge_vote", "gm", challenge=c["id"], voter=voter, verdict=cmd.verdict)
    outcome = _tally(c, final=False)
    if outcome is not None:
        _resolve(tx, c, outcome)


class ChallengeRefuseCmd(Cmd):
    type: Literal["challenge_refuse"] = "challenge_refuse"
    challenge: str = Field(min_length=1, max_length=32)


def _h_refuse(tx: "Tx", cmd: ChallengeRefuseCmd) -> None:
    c = _get(tx, cmd.challenge)
    a = tx.ctx.actor
    if not (a.role == "system" or (a.role == "player" and c["performer"] in a.heroes)):
        raise EngineReject("forbidden", "only the performer can decline")
    _resolve(tx, c, "refused")


class ChallengeCloseCmd(Cmd):
    type: Literal["challenge_close"] = "challenge_close"
    challenge: str = Field(min_length=1, max_length=32)


def _h_close(tx: "Tx", cmd: ChallengeCloseCmd) -> None:
    require_host_or_gm(tx)
    c = _get(tx, cmd.challenge)
    _resolve(tx, c, _tally(c, final=True) or "neutral")


def install(hooks: "Hooks") -> None:
    hooks.register_command(ChallengeVoteCmd, _h_vote)
    hooks.register_command(ChallengeRefuseCmd, _h_refuse)
    hooks.register_command(ChallengeCloseCmd, _h_close)
