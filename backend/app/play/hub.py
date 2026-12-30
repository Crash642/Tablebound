"""Role-filtered playthrough push over WebSocket ``/ws/v2/playthroughs/{pid}`` (ADR-0013).

Connection
  1. client connects; within 5 s it sends ``{"type": "auth", "token": <device token> | null, "as": "pc" | "display"}``.
     LAN: a valid hero / gm_remote token bound to this playthrough is required (else close 4401); ``as`` is ignored.
     Loopback without a token: ``as=display`` -> display (public view), otherwise the computer (``pc``).
     Editor tests: only ``pc`` on loopback (else 4403). Unknown playthrough: 4404.
  2. server sends ``hello``, then ``lobby`` (while a lobby exists) and the current ``view`` (reconnect = the
     same, so a reconnecting phone gets its own seat back with the current pending check).
Server -> client
  {"type": "hello", "protocol": "play-1", "role", "playthrough_id", "device_id", "seat_id"}
  {"type": "view", "revision", "status", "view", "log", "log_seq"[, "log_reset"][, "log_gap"]}
                                                            # view = gm_view | public_view | hero_view (+ remote)
  {"type": "lobby", "lobby"}                                # lobby view as this principal may see it
  {"type": "result", "result"}                              # answer to a WS command (same shape as REST)
  {"type": "error", "error": {"code", "message", "params"}}
  {"type": "stage", "maps": [{"id", "shown"}]}              # hero phones only, see «Shared dice»
  {"type": "sound", "mine", "taken", "said": [<telling>]}   # screens of this computer only, see «One source of sound»
  {"type": "pong"}
Client -> server
  {"type": "command", "command": {"command_id", "type", "expected_revision", "payload"}}
  {"type": "resync"}   {"type": "ping"}
  {"type": "stage", "shown": <log seq> | null}              # the shared map on this computer, see «Shared dice»
  {"type": "sound", "can": bool[, "take": true]}   {"type": "said", "play": <telling>}     # screens of this computer only
Log delivery (audit F09): every connection keeps a monotonic log cursor — the last log seq it was given.
Each ``view`` carries EVERY log entry this viewer may read with ``cursor < seq <= log_seq`` (the rendered state's
counter), read from the command registry and filtered by the same audience rule as before; the cursor then moves
to ``log_seq``. So whatever the order in which commits and pushes interleave, a socket gets each visible entry once,
in seq order, never ahead of the state it comes with. The first view of a connection starts the cursor at the
current state (log empty, as before) unless the auth message carries ``"log_since": <last seq the client holds>``
— then the entries after it are delivered first (a reconnect loses nothing the registry still keeps; ``log_gap``
says when it no longer reaches back that far). ``log_reset`` marks a counter that went back (a resumed save): the
client's older entries belong to the abandoned timeline.
Revocation closes the socket with 4401. Pings, resyncs and idle never write to the database; views are sent
only when the revision moved past what this connection already has (or on resync / reconnect).
Shared dice: a shared map (the host's field, the table window) throws the public dice one after another and says up to
which log entry it has shown them; the phones get that list and tell an enemy's answer when its dice have landed there.
It is presentation only: nothing is stored, no command, view or log waits for it, a phone cannot send it, and a map
that is closed, hidden (null) or disconnected is simply no longer in the list.
A light watcher reads only the revision column (1.5 s) so commands sent through other routes
(/api/v2/playthroughs/...) are pushed too.
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from app.game.engine import secret_items
from app.play.principal import PlayPrincipal
from app.play.table import board_for, table_block
from app.store.playthroughs import Audience, Playthroughs, _pc_heroes, audience_for

PROTOCOL = "play-1"
SAID = 400                                # tellings of a game that are remembered as begun


def audience_of(who: PlayPrincipal, info: dict, state: dict) -> Audience:
    if who.kind == "display":
        return Audience("public")
    return audience_for(who.store_actor(), who.lan, info["mode"], info["test"], state)


def remote_block(version: dict, state: dict) -> dict:
    """Extra data for the GM remote: what it may trigger / acknowledge. GM-entitled, no full state dump."""
    camp = version.get("campaign") or {}
    defs = version.get("defs") or {}
    scene = next((s for s in camp.get("scenes", []) if s.get("id") == state.get("scene")), None) or {}
    pause = state.get("pause")
    return {"events": [{"id": k, "name": (defs.get(k) or {}).get("name", k), "category": (defs.get(k) or {}).get("category")}
                       for k in _upcoming(camp, scene, state)],
            "triggers": [_trigger_info(t, scene, camp, defs, state) for t in scene.get("triggers", [])],
            "pause": {"kind": pause.get("kind"), "id": pause.get("id"), "awaiting": list(pause.get("awaiting") or [])}
            if isinstance(pause, dict) else None,
            "enemy_control": (state.get("enemy_control") or {}).get("mode"),
            "enemy_control_requested": (state.get("enemy_control") or {}).get("requested")}


def _upcoming(camp: dict, scene: dict, state: dict, n: int = 5) -> list[str]:
    """C-FTS-04: the events the GM may run now — the next unused ones of this scene's pool, then of the global pool
    (the same prepared order the engine draws from), never every event definition of the campaign."""
    pools = (state.get("events") or {}).get("pools") or {}
    out: list[str] = []
    for key, pool in ((f"scene:{scene.get('id')}", scene.get("event_pool")), ("global", camp.get("global_events"))):
        st = pools.get(key)
        if st:
            if st.get("exhausted"):
                continue
            used = set(st.get("used") or [])
            nxt = [e for e in (st.get("order") or [])[st.get("cursor") or 0:] if e not in used][:n]
        else:
            nxt = list((pool or {}).get("events") or [])[:n]
        out += [e for e in nxt if e not in out]
    return out


def _name(defs: dict, ref: Any) -> str | None:
    d = defs.get(ref) if isinstance(ref, str) else None
    return (d or {}).get("name") if isinstance(d, dict) else None


def _trigger_info(t: dict, scene: dict, camp: dict, defs: dict, state: dict) -> dict:
    """C-FTS-03/04: what a prepared trigger does, in names the GM can read (no internal ids on screen)."""
    fired = ((state.get("world") or {}).get("triggers") or {}).get("fired") or {}
    ops = []
    for o in t.get("ops") or []:
        k = o.get("op")
        item: dict[str, Any] = {"op": k}
        if k == "start_quest":
            item["name"] = _name(defs, o.get("quest"))
        elif k in ("spawn_encounter", "spar"):
            item["name"] = _name(defs, o.get("encounter"))
        elif k in ("give_item", "remove_item", "apply_effect", "remove_effect"):
            item["name"] = _name(defs, o.get("item") or o.get("effect"))
        elif k == "narrate":
            item["text"] = ((camp.get("texts") or {}).get(o.get("text_id")) or "")[:160] or None
        elif k == "reveal_area":
            item["area"] = o.get("area")
        ops.append(item)
    obj = next((p for p in scene.get("placements") or [] if p.get("id") == t.get("object_id")), None)
    return {"id": t.get("id"), "source": t.get("source"), "once": t.get("once", True),
            "used": bool(fired.get(f"{scene.get('id')}:{t.get('id')}")),
            "object": _name(defs, (obj or {}).get("ref")) if obj else None, "ops": ops}


def _display(plays: Playthroughs) -> dict:
    from app.services import settings as settings_svc
    try:
        with plays.store.sm() as db:
            return settings_svc.display_block(db)
    except Exception:          # settings never block a game view: the defaults apply
        return settings_svc.Gameplay().model_dump(mode="json")


def open_vote(state: dict) -> dict | None:
    q = (((state.get("world") or {}).get("dialogue") or {}).get("active") or {}).get("party")
    return q if q and q.get("mode") == "vote" else None


def _asked(view: dict, who: PlayPrincipal, state: dict, online: set[str]) -> None:
    """A question to the whole party on the screens of this computer. The projector answers nothing: it gets no list of
    a hero who plays from the computer. The computer learns whose phone is gone (``offline``): only such a hero may be
    left out of the decision."""
    d = (view.get("world") or {}).get("dialogue") or {}
    q = d.get("party")
    if q and who.kind == "display":
        d.update(party=dict(q, seats=[]), options=[])
    elif q and who.kind == "pc" and open_vote(state):
        lost = [h for h in q["heroes"] if h not in q["voted"] and state["characters"][h].get("controller") not in ("pc", *online)]
        if lost:
            d["party"] = dict(q, offline=lost)


HAND = ("legal_moves_by_hero", "actions_by_hero", "abilities_by_hero")


def _hand(plays: Playthroughs, state: dict, version: dict) -> dict | None:
    """What this computer needs to play the heroes given to it (their phones are gone): where they may step, what they
    may do, their cards. The computer of a party without a Game Master is everybody's screen, so a card names only what
    is used by itself — the weapon, the armour, food and dressings; a thing that only matters for the story is left out
    without a word (in a talk its answer opens by itself), and so is what the hero was given in private: it stays the
    hero's and is seen again on a phone. The projector gets nothing of this."""
    mine = _pc_heroes(state)
    if not mine:
        return None
    own = plays.role_view(state, version, Audience("heroes", tuple(h for h in state["heroes"] if h in mine)))
    cards = own.get("mine") or {own["viewer"]: own["me"]}
    names: dict[str, dict] = {}
    for hero, card in cards.items():
        opts = card["item_options"]
        secret = secret_items(state.get("world") or {}, hero, card["inventory"])
        opts["carried"] = [dict(e, count=e["count"] - secret[e["item"]]) for e in opts["carried"]
                           if e["actions"] and e["count"] > secret[e["item"]]]
        useful = {e["item"]: e["count"] for e in opts["carried"]}
        card["inventory"] = [i for i, n in useful.items() for _ in range(n)]
        for ref in (*useful, *card["abilities"], *(x for x in card["equipped"].values() if x)):
            if ref in own["names"]:
                names[ref] = own["names"][ref]
    for acts in own["actions_by_hero"].values():
        for entry in acts["objects"].values():
            for it in entry["interactions"]:
                it.pop("key", None)              # whether a key is in the bag is not said aloud: the action tells
    exits = [{k: v for k, v in e.items() if k != "can_pass"} for e in own["exits"]]
    talk = ((state.get("world") or {}).get("dialogue") or {}).get("active") or {}
    # a talk in private stays with the phone it was held on: this screen may only end it
    alone = {"private_talk": {"session": talk["id"], "hero": talk["hero"]}} if talk.get("private") and talk.get("hero") in mine else {}
    # a roll of such a talk that real dice were already asked for is still thrown, here and by hand: how many dice and of
    # which kind is all this screen learns, not what they are for, how hard it is or how good the hero is at it
    roll = state.get("pending") or {}
    if roll.get("hero") in mine and (roll.get("context") or {}).get("private"):
        alone["my_pending"] = {"check": roll["id"], "dice_count": roll["dice_count"], "dice_sides": roll["dice_sides"]}
    return {"mine": cards, "names": names, "exits": exits, **{k: own[k] for k in HAND}, **alone}


def render(plays: Playthroughs, who: PlayPrincipal, info: dict, state: dict, version: dict,
           log: list[dict] | None = None, online: set[str] | frozenset[str] = frozenset()) -> dict:
    aud = audience_of(who, info, state)
    view = plays.role_view(state, version, aud, here=not who.lan)
    _asked(view, who, state, set(online))
    if who.kind == "pc" and info["mode"] == "no_gm" and not info["test"] and (hand := _hand(plays, state, version)):
        view = dict(view, hand=hand)
    # the GM remote phone, and (D3, C-FTS-03) the GM at the computer: prepared triggers/events with readable names
    if info["mode"] == "gm" and ((who.kind == "gm_remote" and not info["test"]) or (who.kind == "pc" and aud.kind == "gm")):
        view = dict(view, remote=remote_block(version, state))
    view = dict(view, display=_display(plays))     # D19/D22: the computer's shared display settings
    view = dict(view, table=table_block(plays, info["id"], state))   # D2: figures + placement (public, no secrets)
    return {"type": "view", "revision": info["revision"], "status": info["status"], "view": view,
            "log": plays.read_log(log or [], state, version, aud, view, here=not who.lan)}


@dataclass(eq=False)
class PConn:
    who: PlayPrincipal
    pid: str
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    last_revision: int = -1
    log_cursor: int | None = None         # F09: the last log seq given to this socket (None: not started yet)
    # F15: a socket attached by the WebSocket endpoint is NOT ready until its first resync (hello, the revocation
    # check, then the view from its own cursor): a publish that lands between attach and that resync skips it —
    # the resync, which loads the state under the same lock, delivers that state and its log exactly once.
    ready: bool = True
    shown: int | None = None              # a shared map: the last log seq whose dice it has shown (None: shows none)
    map_id: int = 0
    can: int = 0                          # B5.4: may sound (its place in the queue; 0: it cannot or must not)
    lock: threading.Lock = field(default_factory=threading.Lock)   # check + render + enqueue, one push at a time

    def push(self, msg: dict) -> None:
        try:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, msg)
        except RuntimeError:      # loop closed: the connection is gone
            pass


class PlayHub:
    def __init__(self, plays: Playthroughs, lobby_view: Callable[[str, PlayPrincipal, set[str]], dict | None]):
        self.plays = plays
        self.lobby_view = lobby_view
        self._lock = threading.Lock()
        self._conns: dict[str, set[PConn]] = {}
        self._maps = 0
        self._queue = 0
        self._speaker: dict[str, PConn] = {}
        self._said: dict[str, list[str]] = {}

    # ------------------------------------------------------------------ registry
    def attach(self, c: PConn) -> None:
        with self._lock:
            self._conns.setdefault(c.pid, set()).add(c)

    def detach(self, c: PConn) -> None:
        with self._lock:
            s = self._conns.get(c.pid)
            if s is not None:
                s.discard(c)
                if not s:
                    self._conns.pop(c.pid, None)
        self.show(c, None)
        self.sound(c, False)

    def conns(self, pid: str) -> list[PConn]:
        with self._lock:
            return list(self._conns.get(pid, ()))

    def connected(self, pid: str) -> set[str]:
        return {c.who.label for c in self.conns(pid) if c.who.is_device}

    # ------------------------------------------------------------------ shared dice (presentation only)
    def maps_message(self, pid: str) -> dict:
        return {"type": "stage", "maps": sorted(({"id": c.map_id, "shown": c.shown} for c in self.conns(pid)
                                                 if c.shown is not None), key=lambda m: m["id"])}

    def show(self, c: PConn, shown: Any) -> None:
        """A shared map has shown the dice up to the log entry ``shown`` (None: it shows none any more)."""
        if c.who.kind not in ("pc", "display"):
            return
        if shown is not None and (not isinstance(shown, int) or isinstance(shown, bool) or shown < 0):
            return
        with self._lock:
            if c.shown == shown:
                return
            c.shown = shown
            if not c.map_id:
                self._maps += 1
                c.map_id = self._maps
        msg = self.maps_message(c.pid)
        for x in self.conns(c.pid):
            if x.who.kind == "hero":
                x.push(msg)

    # ------------------------------------------------------------------ one source of sound (presentation only, B5.4)
    def sound(self, c: PConn, can: Any, take: Any = False) -> None:
        """A window of this computer says whether it can sound (the chosen output, unlocked by a hand). One window of a game
        sounds: the leading one before a mirror, the first that can, and it goes on until it cannot, leaves or another one is told
        to take over. Nothing of it is saved."""
        if c.who.kind not in ("pc", "display") or c.who.lan:
            return
        with self._lock:
            was = self._speaker.get(c.pid)
            if can is True:
                if not c.can or take is True:
                    self._queue += 1
                    c.can = self._queue
            else:
                c.can = 0
            now = was if was is not None and was.can and not (take is True and c.can) else None
            if now is None:
                able = [x for x in self._conns.get(c.pid, ()) if x.can]
                now = c if take is True and c.can else min(able, key=lambda x: (x.who.kind != "pc", x.can), default=None)
            if now is None:
                self._speaker.pop(c.pid, None)
            else:
                self._speaker[c.pid] = now
            changed = now is not was
        for x in self.conns(c.pid) if changed else [c]:
            if x.who.kind in ("pc", "display") and not x.who.lan:
                x.push(self.sound_message(x))

    def sound_message(self, c: PConn) -> dict:
        with self._lock:
            s = self._speaker.get(c.pid)
            return {"type": "sound", "mine": s is c, "taken": s is not None and s is not c, "said": list(self._said.get(c.pid, ()))}

    def said(self, c: PConn, play: Any) -> None:
        """The window that sounds has begun this telling: no other one, no reload and no packet that comes late says it again."""
        if not isinstance(play, str) or not 0 < len(play) <= 120:
            return
        with self._lock:
            if self._speaker.get(c.pid) is not c:
                return
            had = self._said.setdefault(c.pid, [])
            if play not in had:
                had.append(play)
                del had[:-SAID]

    def told(self, pid: str, plays: list[str]) -> None:
        """A game is opened from its save: what stands on the screen has been told, everything else may be told anew."""
        with self._lock:
            self._said[pid] = list(plays)
        for x in self.conns(pid):
            if x.who.kind in ("pc", "display") and not x.who.lan:
                x.push(self.sound_message(x))

    def close_device(self, device_id: str) -> None:
        with self._lock:
            targets = [c for s in self._conns.values() for c in s if c.who.device_id == device_id]
        for c in targets:
            c.push({"type": "_close", "code": 4401})

    def close_playthrough(self, pid: str, code: int = 4410) -> None:
        for c in self.conns(pid):
            c.push({"type": "_close", "code": code})

    # ------------------------------------------------------------------ push (any thread)
    def _logged(self, c: PConn, info: dict, state: dict, msg: dict, legacy: list[dict] | None,
                windows: dict[int, tuple[list[dict], bool]], version: dict, live: bool = True) -> dict:
        """The view message for this socket with its log: the visible entries after its cursor up to the state's
        counter (the cursor moves). A state without a counter (a test reducer) keeps the committing command's log."""
        upto = state.get("log_seq") if isinstance(state, dict) else None
        if not isinstance(upto, int):
            return dict(msg, log=self.plays.read_log(legacy or [], state, version, audience_of(c.who, info, state), msg["view"], live, here=not c.who.lan))
        extra: dict[str, Any] = {}
        cur = c.log_cursor
        if cur is None:
            cur = upto
        elif cur > upto:                  # the counter went back (a resumed save): start again from the state
            cur = upto
            extra["log_reset"] = True
        if cur not in windows:
            windows[cur] = self.plays.log_window(c.pid, cur, upto)
        entries, complete = windows[cur]
        if not complete:
            extra["log_gap"] = True
        c.log_cursor = upto
        return dict(msg, log=self.plays.read_log(entries, state, version, audience_of(c.who, info, state), msg["view"], live, here=not c.who.lan),
                    log_seq=upto, **extra)

    def resync(self, c: PConn, since: int | None = None) -> dict | None:
        """The connection's current view (connect, ``resync``, the revision watcher): the state with the log the
        socket has not had yet. ``since``: on connect, the last seq the client already holds (a reconnect)."""
        with c.lock:
            # F15: loaded under the socket's lock — a publish waiting for it then sees this revision and only sends a
            # newer one; a publish that ran before it skipped a not-ready socket, and this load comes after its commit
            info, state = self.plays.load(c.pid)
            version = self.plays.version_of(c.pid)
            if info["revision"] < c.last_revision:
                return None               # a newer state was pushed meanwhile: an older one never follows it
            if since is not None and c.log_cursor is None and since >= 0:
                c.log_cursor = since
            # a socket that connects now (again) reads what it missed; what sounded meanwhile stays unheard
            msg = self._logged(c, info, state, render(self.plays, c.who, info, state, version, online=self.connected(c.pid)),
                               None, {}, version, live=c.ready)
            c.last_revision = max(c.last_revision, info["revision"])
            c.ready = True
            c.push(msg)
        return msg

    def publish(self, pid: str, log: list[dict] | None = None, force: bool = False, kinds: tuple[str, ...] = ()) -> None:
        """Push the current state to every socket of this playthrough that does not have it yet (``force``: to
        all; ``kinds``: to these screens only). ``log`` is only used for a state without a log counter (test reducers); the engine's log is read from
        the registry per socket (F09), so a push that comes late or is skipped never loses entries."""
        conns = self.conns(pid)
        if not conns:
            return
        info, state = self.plays.load(pid)
        version = self.plays.version_of(pid)
        online = self.connected(pid)
        cache: dict[Any, dict] = {}
        windows: dict[int, tuple[list[dict], bool]] = {}
        for c in conns:
            if kinds and c.who.kind not in kinds:
                continue
            with c.lock:
                if not c.ready:
                    continue      # F15: its first resync (still to come) delivers this state from its own cursor
                if info["revision"] < c.last_revision or (not force and info["revision"] == c.last_revision):
                    continue      # never an older state after a newer one (concurrent pushes)
                key = (c.who.kind, c.who.lan, c.who.device_id if c.who.kind != "pc" else None)
                view = cache.get(key)
                if view is None:
                    view = cache[key] = render(self.plays, c.who, info, state, version, online=online)
                c.last_revision = max(c.last_revision, info["revision"])
                c.push(self._logged(c, info, state, view, log, windows, version))

    def publish_all(self) -> None:
        """The computer's shared settings changed (display, language): every open game view is sent again."""
        with self._lock:
            pids = list(self._conns)
        for pid in pids:
            try:
                self.publish(pid, force=True)
            except Exception:      # one broken playthrough never stops the others from following
                continue

    def publish_presence(self, pid: str) -> None:
        """A phone came or went: while the party decides, the computer sees at once who can still answer."""
        if any(c.who.kind == "pc" for c in self.conns(pid)) and open_vote(self.plays.load(pid)[1]):
            self.publish(pid, force=True, kinds=("pc",))

    def publish_lobby(self, pid: str) -> None:
        conns = self.conns(pid)
        if not conns:
            return
        online = self.connected(pid)
        for c in conns:
            lv = self.lobby_view(pid, c.who, online)
            if lv is not None:
                c.push({"type": "lobby", "lobby": lv})

    def revision(self, pid: str) -> int | None:
        from app.store.db import PlaythroughRow
        with self.plays.store.sm() as db:
            r = db.get(PlaythroughRow, pid)
            return None if r is None else r.revision
