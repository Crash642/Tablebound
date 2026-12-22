"""Decision oracle for a playthrough of «Ведьмы. Седьмая ложка» (``witches_spoon``) through the interface.

Same protocol and the same way to start it as ``e2e/tests-play/campaign_oracle.py``: the browser test sends the player's
view, this process answers with ONE command, the test performs it with clicks and sends the fresh view. The shipped
auto-player stops in this campaign (it goes round between the house and the cellar), so the decisions come from the
story player instead: ``tools/balance/story.py``, class ``StoryAgent``, strategy ``story``, player-observable knowledge.

    TB_ROOT=<repository> python -X utf8 spoon_oracle.py        # default TB_ROOT: the repository this file is in

Protocol (one JSON object per line, UTF-8):
  stdin  first line: {"campaign": "witches_spoon", "view": <PC view>, "budget": <hero turns>}
         optional:   "seed": <int> (which of several equally good answers is taken), "policy": <name from story.POLICIES>;
                     without them the environment decides: TB_ORACLE_SEED (1), TB_ORACLE_POLICY (story)
  stdout {"cmd": {...}}                          a command for the UI to perform
  stdin  {"ok": true|false, "code": "...", "view": <PC view>}
  stdout {"done": {"outcome", "unfinished", "detail"}, "tail": [...], "notes": {...}}

What is read: the views of the protocol, and from TB_ROOT the rules and the published campaign of THAT tree (class cards,
item labels, the ids of the scenes' tasks, which answers only close a talk). There is no game here: no state, no dice, no
log. ``story.Recorder`` measures from the engine's log and is replaced by ``Notebook``, which only keeps a readable trail.
Nothing is written into TB_ROOT (no byte code either).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("TB_ROOT") or HERE.parents[1]).resolve()
for p in (ROOT / "backend" / "tests", ROOT / "backend", ROOT):
    sys.path.insert(0, str(p))

from app.game import publish  # noqa: E402
from app.game.builtin_campaigns import load_builtin, publish_builtin  # noqa: E402
from app.game.engine import Actor, build_context  # noqa: E402
from tools.balance import agent as base_agent, story  # noqa: E402

CAMPAIGN = "witches_spoon"
IN = sys.stdin
OUT = sys.stdout


def _send_line(msg: dict) -> None:
    OUT.write(json.dumps(msg, ensure_ascii=False) + "\n")
    OUT.flush()


def _read_line() -> dict:
    line = IN.readline()
    if not line:
        raise SystemExit(0)            # the test went away
    return json.loads(line)


class UiDriver:
    """Stands where the agent expects the engine's driver: rules and definitions are real, everything about the game is
    what the latest view shows. Commands go out through the protocol."""

    def __init__(self, ctx: Any, view: dict):
        self.ctx = ctx
        self.view = view
        self.commands = 0
        self.logs: list = []

    @property
    def pt(self) -> Any:
        v = self.view
        chars = {h["id"]: SimpleNamespace(alive=bool(h["alive"]), name=h.get("name"), max_hp=h["max_hp"]) for h in v["heroes"]}
        return SimpleNamespace(characters=chars, heroes=[h["id"] for h in v["heroes"]], pause=None, flags={},
                               scene=(v.get("scene") or {}).get("id"), combat=v.get("combat"), outcome=v.get("outcome"))

    @property
    def over(self) -> bool:
        return self.view.get("outcome") is not None

    def settle(self) -> None:
        """Pauses and physical rolls are closed by the test through the interface before it answers."""

    def try_(self, cmd: dict) -> Any:
        _send_line({"cmd": cmd})
        ans = _read_line()
        self.view = ans["view"]
        self.commands += 1
        rej = None if ans["ok"] else SimpleNamespace(code=ans.get("code") or "rejected")
        return SimpleNamespace(ok=bool(ans["ok"]), rejection=rej, logs=[], state=None)


class Notebook:
    """In place of ``story.Recorder``: no measuring, only the trail printed when a run stops early."""

    def __init__(self, agent: "SpoonAgent", trace: bool = False):
        self.agent = agent
        self.tried: dict[tuple[str, str], set[str]] = {}      # read by the strategy «everybody retries a failed check»

    def _note(self, s: str) -> None:
        self.agent.notes.note(f"[{self.agent.d.pt.scene}] {s}")

    def before(self, cmd: dict) -> None: ...

    def sync(self) -> None: ...

    def options(self, h: str, npc: str, dlg: dict, shown: list[dict]) -> None: ...

    def refused(self, cmd: dict, code: str) -> None:
        self._note(f"refused {code}: {json.dumps(cmd, ensure_ascii=False)}")

    def talk(self, h: str, npc: str, n: int) -> None:
        self._note(f"{h} opens {npc}" + (" again" if n else ""))

    def answer(self, h: str, npc: str, dlg: dict, o: dict | None, kind: str) -> None:
        self._note(f"{h} at {npc}: " + ("leaves" if o is None else f"{o['id']} «{o['text']}»"))

    def last_check_failed(self, h: str) -> bool:
        return False


class SpoonAgent(story.StoryAgent):
    def send(self, cmd: dict) -> bool:
        """One command through the interface. The pauses it opens are already closed when the answer comes. A button the
        test did not find («ui_missing») is asked for twice more — the page may be late; the test counts every miss itself."""
        for _ in range(3):
            out = self.d.try_(cmd)
            self.notes.actions[cmd["type"]] += 1
            if out.ok:
                return True
            self.notes.rejected[out.rejection.code] += 1
            self.last_rejection = out.rejection.code
            self.rec.refused(cmd, out.rejection.code)
            if out.rejection.code != "ui_missing" or self.d.over:
                break
        return False

    def view(self, h: str) -> dict:
        """The hero's own view out of the computer's view. A device that leads several heroes gets the first hero's view
        with every hero's legal moves, actions and private card («mine»); an exit is judged for each hero separately."""
        v = self.d.view
        if v.get("viewer") == h or "mine" not in v:
            return v
        out = dict(v)
        out["viewer"] = h
        out["me"] = v["mine"].get(h, v["me"])
        out["legal_moves"] = (v.get("legal_moves_by_hero") or {}).get(h, [])
        out["exits"] = [{**e, "condition_met": (e.get("condition_met_by") or {}).get(h, e["condition_met"])} for e in v["exits"]]
        return out


class ExitWords:
    """Answers that only close the talk («К карте»): the story player's own words plus the ones of the loaded campaign."""

    def __init__(self, version: Any, words: Any):
        self.words = words
        pure: dict[str, bool] = {}
        for d in version.defs.values():
            for node in (d.get("nodes") or []) if d.get("kind") == "dialogue" else []:
                for o in node.get("options") or []:
                    only_closes = not o.get("ops") and not o.get("check") and not o.get("next")
                    pure[o["text"]] = pure.get(o["text"], True) and only_closes
        self.pure = {t for t, yes in pure.items() if yes}

    def search(self, text: str) -> bool:
        return text in self.pure or bool(self.words.search(text))


def main_tasks(version: Any) -> dict[str, str]:
    """scene -> its own task: the required quest that starts in the scene (by an event on arrival, else by a talk there)."""
    defs = version.defs
    out: dict[str, str] = {}
    for scene in version.campaign.scenes:
        s = scene.model_dump(mode="json")
        by_event = [op["quest"] for t in s.get("triggers") or [] if t.get("source") == "scene_enter"
                    for op in t.get("ops") or [] if op.get("op") == "start_quest"]
        by_talk = [op["quest"] for p in s.get("placements") or [] for did in (defs.get(p.get("ref") or "") or {}).get("dialogues") or []
                   for node in defs[did].get("nodes") or [] for o in node.get("options") or [] for op in o.get("ops") or []
                   if op.get("op") == "start_quest"]
        found = [q for q in by_event or by_talk if not (defs.get(q) or {}).get("optional", True)] or by_event or by_talk
        if found:
            out[s["id"]] = found[0]
    return out


def published(campaign: str) -> Any:
    """The published version of the tree under test. The publication check (a search through the whole story, 10–35 s on a
    busy machine) is left out: the server has made it, and it adds nothing to the content or to its hash."""
    check, publish.validate_campaign = publish.validate_campaign, lambda *_a, **_k: []
    try:
        return publish_builtin(load_builtin(campaign))
    finally:
        publish.validate_campaign = check


def make_agent(campaign: str, view: dict, *, seed: int = 1, policy: str = "story") -> SpoonAgent:
    if campaign != CAMPAIGN:
        raise ValueError(f"this oracle plays {CAMPAIGN} only (got {campaign}); the others have campaign_oracle.py")
    version = published(campaign)
    ctx = build_context(version, Actor("system"), installers=())           # rules and definitions, no game
    story.MAIN_QUEST = {**story.MAIN_QUEST, **main_tasks(version)}
    story.CANCEL = ExitWords(version, story.CANCEL)
    story.Recorder = Notebook
    base_agent.Driver = lambda *_a, **_k: UiDriver(ctx, view)                # the agent's constructor asks for a driver
    return SpoonAgent(version, [], policy=story.POLICIES[policy], seed=seed, heroes=[{"id": h["id"]} for h in view["heroes"]])


def main() -> None:
    sys.stdin.reconfigure(encoding="utf-8")   # type: ignore[attr-defined]
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    first = _read_line()
    agent = None
    try:
        agent = make_agent(first["campaign"], first["view"], policy=first.get("policy") or os.environ.get("TB_ORACLE_POLICY") or "story",
                           seed=int(first.get("seed") or os.environ.get("TB_ORACLE_SEED") or 1))
        res = agent.play(int(first.get("budget", 3000)))
    except SystemExit:
        return
    except Exception as e:                      # a crash of the oracle is reported, not hidden
        res = {"outcome": None, "unfinished": "oracle_error", "detail": f"{type(e).__name__}: {e}"[:400]}
    n = agent.notes if agent is not None else SimpleNamespace(steps=[], actions={}, rejected={})
    _send_line({"done": res, "tail": n.steps[-20:],
                "notes": {"actions": dict(n.actions), "rejected": dict(n.rejected),
                          "hero_turns": agent.hero_turns if agent is not None else 0}})


if __name__ == "__main__":
    main()
