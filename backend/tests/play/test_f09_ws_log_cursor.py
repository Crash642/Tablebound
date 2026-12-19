"""Audit F09: the WebSocket log never lags the revision and never loses or repeats an entry.

Before the fix every push rendered the CURRENT state with only the committing command's log: two commits before
the first push gave the observer state B with log A, and the push of B was skipped (``last_revision``) — B's
entries never arrived over the socket. Now each socket has a monotonic log cursor and every push carries all the
entries it may read up to the rendered state's counter (read from the command registry).

These tests drive the real hub and store of a running app with a CONTROLLED order: commits go through
``PlayService.command(publish=False)`` and the pushes are called by hand, in every interleaving that matters —
two commits then two pushes, push between commits, forced pushes, a late push of an older state, a reconnect in
between — on recording sockets (a hero phone, the other hero's phone, the shared display, the computer). After
each scenario, per socket: log seqs strictly increasing, no duplicates, no gaps against the server's visible log,
each message's entries belong to revisions up to its own, and the last view equals the server's current view.
"""

from __future__ import annotations

import uuid

import pytest

from app.play.hub import PConn, audience_of, render
from app.play.principal import PlayPrincipal
from app.store.playthroughs import PlayCommand, visible_log


class Rec:
    """A socket that records what the hub would send (no event loop: the push is captured synchronously)."""

    def __init__(self, hub, pid: str, who: PlayPrincipal, attach: bool = True):
        self.conn = PConn(who=who, pid=pid, loop=None)          # type: ignore[arg-type]
        self.msgs: list[dict] = []
        self.conn.push = self.msgs.append                       # type: ignore[method-assign]
        if attach:
            hub.attach(self.conn)

    def views(self) -> list[dict]:
        return [m for m in self.msgs if m.get("type") == "view"]

    def seqs(self) -> list[int]:
        return [e["seq"] for m in self.views() for e in m["log"]]


class Game:
    def __init__(self, env):
        self.env = env
        self.svc = env.svc
        self.hub = env.svc.hub
        self.pid, devs = env.group("no_gm", heroes=2)
        env.start(self.pid)
        self.who: dict[str, PlayPrincipal] = {}
        for _, _, token in devs:
            p = self.svc.pairing.resolve(token, True)
            self.who[p.seat_id] = p
        self.counter: dict[int, int] = {}       # revision -> the state's log counter at that revision
        self.entries: dict[int, dict] = {}      # every committed entry by seq (the server's full log)
        self._note()

    def _note(self) -> None:
        info, st = self.svc.plays.load(self.pid)
        self.counter[info["revision"]] = st["log_seq"]

    def state(self) -> tuple[dict, dict]:
        return self.svc.plays.load(self.pid)

    def commit(self, type_: str, **payload) -> dict:
        """One committed command, NOT pushed (the test decides when the hub publishes)."""
        info, st = self.state()
        hero = payload.setdefault("hero", st["turn"]["active"])
        cmd = PlayCommand(command_id=uuid.uuid4().hex, type=type_, expected_revision=info["revision"], payload=payload)
        res = self.svc.command(self.pid, cmd, self.who[hero], publish=False)
        assert res["status"] == "committed", res
        for e in res["_log_all"]:
            self.entries[e["seq"]] = e
        self._note()
        return res

    def end_turn(self) -> dict:
        return self.commit("end_turn")

    def socks(self) -> dict[str, Rec]:
        return {"h1": Rec(self.hub, self.pid, self.who["h1"]), "h2": Rec(self.hub, self.pid, self.who["h2"]),
                "display": Rec(self.hub, self.pid, PlayPrincipal("display", False)),
                "pc": Rec(self.hub, self.pid, PlayPrincipal("pc", False))}

    def visible(self, rec: Rec, lo: int, hi: int) -> list[int]:
        """The server's log entries this socket may read with lo < seq <= hi."""
        info, st = self.state()
        aud = audience_of(rec.conn.who, info, st)
        return [e["seq"] for e in visible_log([self.entries[s] for s in sorted(self.entries) if lo < s <= hi], aud)]

    def check(self, rec: Rec, base: int, name: str) -> None:
        views = rec.views()
        assert views, name
        seqs = rec.seqs()
        assert seqs == sorted(seqs) and len(seqs) == len(set(seqs)), (name, "order/duplicates", seqs)
        # each message: exactly the visible entries after the previous message's state up to its own state
        prev = base
        revs = [m["revision"] for m in views]
        assert revs == sorted(revs), (name, "revision went back", revs)
        for m in views:
            upto = self.counter[m["revision"]]
            got = [e["seq"] for e in m["log"]]
            assert got == self.visible(rec, prev, upto), (name, "message log != its revision's log", m["revision"])
            assert all(e["seq"] <= upto for e in m["log"]), (name, "entry ahead of its state")
            prev = max(prev, upto)
        # nothing lost overall, the last view is the server's current one
        info, st = self.state()
        assert seqs == self.visible(rec, base, st["log_seq"]), (name, "lost entries")
        assert views[-1]["revision"] == info["revision"], name
        fresh = render(self.svc.plays, rec.conn.who, info, st, self.svc.plays.version_of(self.pid))
        assert views[-1]["view"] == fresh["view"], (name, "final view != server view")


@pytest.fixture
def game(env):
    return Game(env)


def test_two_commits_then_two_pushes_lose_nothing(game):
    """The audit's interleaving: commit A, commit B, then publish(A), publish(B) — B's entries must arrive."""
    socks = game.socks()
    game.hub.publish(game.pid, force=True)        # a first view for everyone (cursor at the current counter)
    base = game.state()[1]["log_seq"]
    a = game.end_turn()
    b = game.end_turn()
    game.hub.publish(game.pid, log=a["_log_all"])
    game.hub.publish(game.pid, log=b["_log_all"])
    for name, r in socks.items():
        assert set(e["seq"] for e in b["_log_all"]) & set(r.seqs()), (name, "B's entries never arrived")
        game.check(r, base, name)


def test_every_interleaving_of_commits_and_pushes(game):
    socks = game.socks()
    game.hub.publish(game.pid, force=True)
    base = game.state()[1]["log_seq"]
    # push after each commit
    game.end_turn()
    game.hub.publish(game.pid)
    # three commits, one push
    for _ in range(3):
        game.end_turn()
    game.hub.publish(game.pid)
    # forced pushes with nothing new, then a commit with a skipped (already delivered) push
    game.hub.publish(game.pid, force=True)
    game.hub.publish(game.pid, force=True)
    game.end_turn()
    game.hub.publish(game.pid)
    game.hub.publish(game.pid)                    # same revision: nothing is sent again
    # a commit whose push never happens, then the revision watcher's resync on one socket and a push for the rest
    game.end_turn()
    game.hub.resync(socks["h2"].conn)
    game.hub.publish(game.pid)
    for name, r in socks.items():
        game.check(r, base, name)


def test_a_late_push_of_an_older_state_is_never_sent_after_a_newer_one(game, monkeypatch):
    socks = game.socks()
    game.hub.publish(game.pid, force=True)
    base = game.state()[1]["log_seq"]
    game.end_turn()
    old = game.state()                            # what a slow publisher thread read before the next commit
    game.end_turn()
    game.hub.publish(game.pid)                    # the fast thread pushes the newer state
    real = game.svc.plays.load
    monkeypatch.setattr(game.svc.plays, "load", lambda pid: old)
    game.hub.publish(game.pid, force=True)        # the slow thread arrives late (even forced)
    assert game.hub.resync(socks["h1"].conn) is None
    monkeypatch.setattr(game.svc.plays, "load", real)
    for name, r in socks.items():
        game.check(r, base, name)


def test_a_reconnect_in_between_gets_what_it_missed(game):
    first = Rec(game.hub, game.pid, game.who["h1"])
    game.hub.resync(first.conn)                   # connect: the current view, the cursor at the current counter
    base = game.state()[1]["log_seq"]
    game.end_turn()
    game.hub.publish(game.pid)
    game.hub.detach(first.conn)                   # the phone drops
    game.end_turn()
    game.end_turn()                               # nobody pushes to it meanwhile
    held = first.seqs()[-1] if first.seqs() else base
    again = Rec(game.hub, game.pid, game.who["h1"])
    game.hub.resync(again.conn, since=first.views()[-1]["log_seq"])      # reconnect with its last seq
    game.end_turn()
    game.hub.publish(game.pid)
    together = Rec(game.hub, game.pid, game.who["h1"], attach=False)
    together.msgs = first.msgs + again.msgs
    game.check(together, base, "h1 across the reconnect")
    assert all(s > held for s in again.seqs())
    # a fresh connection without log_since starts at the current state (log empty, as before) — no replay
    fresh = Rec(game.hub, game.pid, game.who["h2"])
    game.hub.resync(fresh.conn)
    assert fresh.views()[0]["log"] == [] and fresh.views()[0]["log_seq"] == game.state()[1]["log_seq"]


def test_log_window_reads_only_the_current_timeline_after_a_resume(game):
    """A resumed save rewinds the counter: entries of the abandoned timeline are never mixed in."""
    plays = game.svc.plays
    game.end_turn()
    saved_rev_counter = game.state()[1]["log_seq"]
    snapshot = game.state()[1]
    game.end_turn()
    game.end_turn()                               # the abandoned timeline: seqs after saved_rev_counter
    abandoned = {s for s in game.entries if s > saved_rev_counter}
    # rewind the live state as resume() does (same playthrough, new revision), then play on
    game.env.write_state(game.pid, lambda st: (st.clear(), st.update(snapshot)))
    from app.store.db import PlaythroughRow
    with game.svc.store.lock, game.svc.store.sm() as db:
        r = db.get(PlaythroughRow, game.pid)
        r.revision += 1
        db.commit()
    res = game.end_turn()
    new = [e["seq"] for e in res["_log_all"]]
    got, complete = plays.log_window(game.pid, saved_rev_counter, game.state()[1]["log_seq"])
    assert complete and [e["seq"] for e in got] == new
    assert [e["kind"] for e in got] == [e["kind"] for e in res["_log_all"]]
    assert abandoned & set(new)                   # the seqs were reused — and the new entries were chosen
    # a socket whose cursor is past the rewound counter is told to start again
    rec = Rec(game.hub, game.pid, game.who["h1"])
    rec.conn.log_cursor = max(abandoned) + 5
    rec.conn.last_revision = 0
    game.hub.publish(game.pid)
    assert rec.views()[-1].get("log_reset") is True and rec.views()[-1]["log"] == []



def test_private_entries_reach_only_their_hero_with_nothing_lost(game):
    """h1 walks to the chest, opens it and takes the potion (a private item_gained for h1, a neutral copy for the
    others) in commits pushed out of order; every socket gets exactly its audience's entries."""
    socks = game.socks()
    game.hub.publish(game.pid, force=True)
    base = game.state()[1]["log_seq"]
    assert game.state()[1]["turn"]["active"] == "h1"
    game.commit("move", x=2, y=2)
    game.commit("interact", object="chest", action="open")
    game.hub.publish(game.pid)
    game.commit("take_item", object="chest")
    game.end_turn()
    game.hub.publish(game.pid)
    game.hub.publish(game.pid)
    for name, r in socks.items():
        game.check(r, base, name)
    private = [s for s, e in game.entries.items() if e["audience"] == "hero:h1"]
    assert private and set(private) <= set(socks["h1"].seqs())
    assert not set(private) & set(socks["h2"].seqs()) and not set(private) & set(socks["display"].seqs())
