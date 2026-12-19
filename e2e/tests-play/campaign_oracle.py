"""Decision oracle for the UI walkthrough of the shipped campaigns (e2e/tests-play/campaigns-ui.spec.ts, task §11).

The balance auto-player ``tools/balance/agent.py`` (``PartyAgent``, the *observable* kind) decides only from what
the server sends a player: the hero view. Here it is fed with the views the Playwright test reads from the real
server through the play API, and every command it wants is NOT applied to an engine: it is printed, the test
performs it through the user interface (clicks on the field, the buttons of the panel), and the test answers with
the result and the fresh view. Nothing is applied here; the oracle never sees the state, only the player's view.

Protocol (one JSON object per line, UTF-8):
  stdin  first line: {"campaign": "<id>", "view": <PC view>, "budget": <hero turns>}
  stdout {"cmd": {...}}                          a command for the UI to perform
  stdin  {"ok": true|false, "code": "...", "view": <PC view>}
  stdout {"done": {"outcome", "unfinished", "detail"}, "tail": [...], "notes": {...}}
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "backend", ROOT / "backend" / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.game.builtin_campaigns import load_builtin, publish_builtin  # noqa: E402
from game.campaign_driver import template_hero  # noqa: E402
from tools.balance.agent import PartyAgent  # noqa: E402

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
    """Stands in for ``campaign_driver.Driver`` inside the agent: the engine context (rules and definitions — the
    class cards and item labels a player reads) is real, the state is only what the latest view shows."""

    def __init__(self, ctx: Any, view: dict):
        self.ctx = ctx
        self.view = view
        self.commands = 0
        self.logs: list = []

    @property
    def pt(self) -> Any:
        v = self.view
        chars = {h["id"]: SimpleNamespace(alive=bool(h["alive"])) for h in v["heroes"]}
        return SimpleNamespace(characters=chars, heroes=[h["id"] for h in v["heroes"]],
                               scene=(v.get("scene") or {}).get("id"), combat=v.get("combat"), flags={},
                               outcome=v.get("outcome"))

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


class UiAgent(PartyAgent):
    def __init__(self, campaign: str, view: dict):
        ids = [h["id"] for h in view["heroes"]]
        version = publish_builtin(load_builtin(campaign))
        # the parent builds its own engine game only for the context; the hero templates do not matter for it
        super().__init__(version, [], heroes=[template_hero(h, "hero_template.warrior.veteran") for h in ids])
        self.d = UiDriver(self.d.ctx, view)
        self.ids = ids

    def view(self, h: str) -> dict:
        """The hero's own view out of the computer's view: a device leading several heroes gets the first hero's view
        with every controlled hero's legal moves, actions and private card («mine»)."""
        v = self.d.view
        if v.get("viewer") == h or "mine" not in v:
            return v
        out = dict(v)
        out["viewer"] = h
        out["me"] = v["mine"].get(h, v["me"])
        out["legal_moves"] = (v.get("legal_moves_by_hero") or {}).get(h, [])
        return out


def main() -> None:
    sys.stdin.reconfigure(encoding="utf-8")   # type: ignore[attr-defined]
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    first = _read_line()
    agent = UiAgent(first["campaign"], first["view"])
    try:
        res = agent.play(int(first.get("budget", 3000)))
    except SystemExit:
        return
    except Exception as e:                      # a crash of the oracle is reported, not hidden
        res = {"outcome": None, "unfinished": "oracle_error", "detail": f"{type(e).__name__}: {e}"[:400]}
    n = agent.notes
    _send_line({"done": res, "tail": n.steps[-20:],
                "notes": {"actions": dict(n.actions), "rejected": dict(n.rejected), "hero_turns": agent.hero_turns}})


if __name__ == "__main__":
    main()
