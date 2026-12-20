"""Re-audit of 5b9ff77 (Astra), F15/F09 — the real WebSocket endpoint, a publish between attach and the first sync.

Before the fix: a phone held the log up to seq N; while it was away three commits wrote N+1..N+3. It reconnected
with ``log_since=N``; the endpoint attached the socket to the hub BEFORE its first resync, and a publish that landed
in between (any other device's command) found ``log_cursor`` empty, took the whole history as delivered and moved
the cursor to the end. The resync then sent the view with log_seq N+3 and **no entries** — and no ``log_gap``.

Now the cursor is set when the connection is created and the socket receives no push before its first resync (the
resync loads the state under the socket's lock). The race is forced deterministically: ``hub.attach`` is wrapped
to publish (forced) right after attaching. Checked: the missed entries arrive once, in order; an ordinary push
afterwards; the shared display (observer); a log older than the kept window gives ``log_gap``; a revoked device
gets nothing; a second reconnect does not replay.
"""

from __future__ import annotations

import pytest
from starlette.websockets import WebSocketDisconnect

from app.play.hub import audience_of
from app.play.principal import PlayPrincipal
from app.store.playthroughs import visible_log

from .conftest import P


def recv_until_revision(s, rev: int, limit: int = 40) -> list[dict]:
    out = []
    for _ in range(limit):
        m = s.receive_json()
        out.append(m)
        if m.get("type") == "view" and m.get("revision") == rev:
            return out
    raise AssertionError(f"no view of revision {rev}: {[x.get('type') for x in out]}")


def connect(client, pid, token=None, as_=None, since=None):
    ws = client.websocket_connect(f"/ws/v2/playthroughs/{pid}")
    s = ws.__enter__()
    s.send_json({"type": "auth", "token": token, **({"as": as_} if as_ else {}),
                 **({"log_since": since} if since is not None else {})})
    return ws, s


def seqs(msgs: list[dict]) -> list[int]:
    return [e["seq"] for m in msgs if m.get("type") == "view" for e in m.get("log", [])]


class Table:
    def __init__(self, env):
        self.env = env
        self.pid, self.devs = env.group("no_gm", heroes=2)
        env.start(self.pid)
        self.heads = {f"h{i + 1}": d[0] for i, d in enumerate(self.devs)}
        self.tokens = {f"h{i + 1}": d[2] for i, d in enumerate(self.devs)}

    def state(self):
        return self.env.svc.plays.load(self.pid)

    def end_turn(self):
        info, st = self.state()
        hero = st["turn"]["active"]
        r = self.env.cmd(self.env.lan, self.pid, "end_turn", rev=info["revision"], headers=self.heads[hero], hero=hero)
        assert r.status_code == 200 and r.json()["status"] == "committed", r.text

    def visible(self, who, lo: int, hi: int) -> list[int]:
        info, st = self.state()
        entries, complete = self.env.svc.plays.log_window(self.pid, lo, hi)
        assert complete
        return [e["seq"] for e in visible_log(entries, audience_of(who, info, st))]

    def principal(self, seat):
        return self.env.svc.pairing.resolve(self.tokens[seat], True)


@pytest.fixture
def table(env):
    return Table(env)


@pytest.fixture
def race(env, monkeypatch):
    """Every attach is followed at once by a forced publish (the publish of another device's command)."""
    hub = env.svc.hub
    real = hub.attach
    calls = []

    def attach_then_publish(conn):
        real(conn)
        hub.publish(conn.pid, force=True)
        calls.append(conn)

    monkeypatch.setattr(hub, "attach", attach_then_publish)
    return calls


def _held(table, seat="h1") -> int:
    ws, s = connect(table.env.lan, table.pid, table.tokens[seat])
    try:
        info, st = table.state()
        msgs = recv_until_revision(s, info["revision"])
        return [m for m in msgs if m.get("type") == "view"][-1]["log_seq"]
    finally:
        ws.__exit__(None, None, None)


def test_f15_publish_between_attach_and_first_sync_loses_nothing(table, race):
    held = _held(table)
    for _ in range(3):
        table.end_turn()
    info, st = table.state()
    want = table.visible(table.principal("h1"), held, st["log_seq"])
    assert want, "the three commits wrote entries h1 may read"
    ws, s = connect(table.env.lan, table.pid, table.tokens["h1"], since=held)
    try:
        msgs = recv_until_revision(s, info["revision"])
        assert race, "the forced publish ran"
        assert msgs[0]["type"] == "hello", "nothing reaches the socket before hello"
        got = seqs(msgs)
        assert got == want, (got, want)                       # each missed entry once, in order
        assert not any(m.get("log_gap") for m in msgs)
        # an ordinary push afterwards: only the new entries, nothing repeated
        table.end_turn()
        info2, st2 = table.state()
        table.env.svc.hub.publish(table.pid)
        more = recv_until_revision(s, info2["revision"])
        assert seqs(more) == table.visible(table.principal("h1"), st["log_seq"], st2["log_seq"])
        assert not set(seqs(more)) & set(got)
    finally:
        ws.__exit__(None, None, None)


def test_f15_the_shared_display_observer_too(table, race):
    ws, s = connect(table.env.pc, table.pid, as_="display")
    info, st = table.state()
    held = [m for m in recv_until_revision(s, info["revision"]) if m["type"] == "view"][-1]["log_seq"]
    ws.__exit__(None, None, None)
    for _ in range(3):
        table.end_turn()
    info, st = table.state()
    want = table.visible(PlayPrincipal("display", False), held, st["log_seq"])
    ws, s = connect(table.env.pc, table.pid, as_="display", since=held)
    try:
        got = seqs(recv_until_revision(s, info["revision"]))
        assert got == want, (got, want)
    finally:
        ws.__exit__(None, None, None)


def test_f15_a_log_older_than_the_kept_window_says_log_gap(table, race, monkeypatch):
    held = _held(table)
    for _ in range(3):
        table.end_turn()
    real = table.env.svc.plays.log_window

    def short_window(pid, a, b, max_rows=512):
        entries, _ = real(pid, a, b, max_rows)
        return entries[-1:], False               # the registry tail no longer reaches back to the cursor

    monkeypatch.setattr(table.env.svc.plays, "log_window", short_window)
    info, _ = table.state()
    ws, s = connect(table.env.lan, table.pid, table.tokens["h1"], since=held)
    try:
        msgs = recv_until_revision(s, info["revision"])
        views = [m for m in msgs if m["type"] == "view"]
        assert views[0].get("log_gap") is True
        assert len(seqs(msgs)) == len(set(seqs(msgs)))
    finally:
        ws.__exit__(None, None, None)


def test_f15_a_device_revoked_at_attach_receives_no_view(table, monkeypatch):
    """Revoked while attaching (and a publish races in): closed with 4401 and not one view reaches it."""
    hub = table.env.svc.hub
    real = hub.attach
    d1 = table.devs[0][1]

    def attach_revoked(conn):
        assert table.env.pc.delete(f"{P}/{table.pid}/devices/{d1}").status_code == 200
        real(conn)
        hub.publish(conn.pid, force=True)

    monkeypatch.setattr(hub, "attach", attach_revoked)
    with table.env.lan.websocket_connect(f"/ws/v2/playthroughs/{table.pid}") as s:
        s.send_json({"type": "auth", "token": table.tokens["h1"]})
        got = []
        with pytest.raises(WebSocketDisconnect) as e:
            for _ in range(10):
                got.append(s.receive_json())
        assert e.value.code == 4401
        assert not [m for m in got if m.get("type") == "view"], got


def test_f15_a_second_reconnect_does_not_replay(table, race):
    held = _held(table)
    for _ in range(2):
        table.end_turn()
    info, st = table.state()
    ws, s = connect(table.env.lan, table.pid, table.tokens["h1"], since=held)
    first = seqs(recv_until_revision(s, info["revision"]))
    ws.__exit__(None, None, None)
    ws, s = connect(table.env.lan, table.pid, table.tokens["h1"], since=st["log_seq"])
    try:
        again = seqs(recv_until_revision(s, info["revision"]))
        assert first and again == []
    finally:
        ws.__exit__(None, None, None)
