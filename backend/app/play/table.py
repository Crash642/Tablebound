"""D2 (audit D2-03..05): the physical-table block every play view carries — public, no secrets.

``view.table`` = {figures, entry, place_seq, ready}
  figures    the lobby's choice (virtual | physical), authoritative for every screen: a new browser, another
             computer, a cleared storage or a reconnect render the same way (no per-browser setting).
  entry      identifies the CURRENT entry onto the map: it changes when the scene changes (transition, A->B->A)
             and when the playthrough is resumed from a save, and differs after an app restart. Screens clear
             every old highlight when it changes and show where the figures stand now.
  place_seq  bumped by the computer's «repeat placement» — every screen (host, table window) shows the cells again.
  ready      the computer confirmed «table ready» for THIS entry (never for a scene id forever).

Kept in memory only: it is table presentation, not game state — no revision, no save format, no engine rule.
Only the computer (loopback, `pc`) may change it.
"""

from __future__ import annotations

import json
import secrets
import threading
import weakref
from typing import Any

_BOOT = secrets.token_hex(3)          # an app restart is always a new entry


class TableBoard:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._s: dict[str, dict] = {}

    def _get(self, pid: str, scene: str | None) -> dict:
        st = self._s.get(pid)
        if st is None:
            st = self._s[pid] = {"n": 1, "scene": scene, "place_seq": 0, "ready_n": None}
        elif st["scene"] != scene:              # another map: a new entry, the old confirmation does not carry over
            st.update(n=st["n"] + 1, scene=scene, ready_n=None)
        return st

    def block(self, pid: str, scene: str | None, figures: str) -> dict:
        with self._lock:
            st = self._get(pid, scene)
            return {"figures": figures, "entry": f"{_BOOT}-{st['n']}", "place_seq": st["place_seq"],
                    "ready": st["ready_n"] == st["n"]}

    def new_entry(self, pid: str) -> None:
        """Resume from a save (even onto the same map): the figures must be placed again."""
        with self._lock:
            st = self._s.get(pid)
            if st is not None:
                st.update(n=st["n"] + 1, ready_n=None)

    def place_again(self, pid: str, scene: str | None) -> None:
        with self._lock:
            st = self._get(pid, scene)
            st["place_seq"] += 1

    def ready(self, pid: str, scene: str | None) -> None:
        with self._lock:
            st = self._get(pid, scene)
            st["ready_n"] = st["n"]


_BOARDS: "weakref.WeakKeyDictionary[Any, TableBoard]" = weakref.WeakKeyDictionary()
_BOARDS_LOCK = threading.Lock()


def board_for(plays: Any) -> TableBoard:
    with _BOARDS_LOCK:
        b = _BOARDS.get(plays)
        if b is None:
            b = _BOARDS[plays] = TableBoard()
        return b


def _lobby_settings(plays: Any, pid: str) -> dict:
    from app.play.db import LobbyRow
    try:
        with plays.store.sm() as db:
            r = db.get(LobbyRow, pid)
            return json.loads(r.settings_json) if r is not None else {}
    except Exception:          # a table hint never blocks a game view
        return {}


def figures_of(plays: Any, pid: str) -> str:
    """The lobby's figures setting; a playthrough without a lobby (editor test) uses drawn figures."""
    f = _lobby_settings(plays, pid).get("figures")
    return f if f in ("virtual", "physical") else "virtual"


def table_block(plays: Any, pid: str, state: dict) -> dict:
    s = _lobby_settings(plays, pid)
    f = s.get("figures") if s.get("figures") in ("virtual", "physical") else "virtual"
    out = board_for(plays).block(pid, state.get("scene"), f)
    if s.get("voice") in ("voice", "text"):
        out = dict(out, voice=s["voice"])      # C-FTS-07: the game's own «озвучка / только текст»
    return out
