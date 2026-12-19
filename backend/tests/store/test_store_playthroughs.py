"""Playthroughs: independence (A05), idempotency / conflicts / stale revision (A06), the single save (U11)."""

import json
import threading
import uuid

import pytest
from sqlalchemy import event

from app.store.db import PlaythroughRow, PlaythroughSaveRow
from app.store.errors import Conflict, NotFound
from app.store.playthroughs import Actor, PlayCommand, Playthroughs, StaleRevision

from .helpers import fake_init, fake_reducer

GM = Actor("gm")


@pytest.fixture
def plays(published):
    return Playthroughs(published, reducer=fake_reducer, initializer=fake_init)


def cmd(t, rev, cid=None, **payload):
    return PlayCommand(command_id=cid or uuid.uuid4().hex, type=t, expected_revision=rev, payload=payload)


def new(plays, **kw):
    return plays.create("camp.one", 1, kw.pop("mode", "gm"), **kw)


def test_two_playthroughs_of_one_campaign_are_independent(plays):
    a, b = new(plays), new(plays)
    assert a["id"] != b["id"]
    plays.apply(a["id"], cmd("inc", 0, by=5), GM)
    assert plays.load(a["id"])[1]["counter"] == 5 and plays.load(b["id"])[1]["counter"] == 0
    plays.save_and_finish(a["id"])
    assert [s["playthrough_id"] for s in plays.list_saves()] == [a["id"]]


def test_idempotent_retry_returns_stored_result(plays):
    p = new(plays)["id"]
    c = cmd("inc", 0, cid="cmd-00000001", by=2)
    r1 = plays.apply(p, c, GM)
    r2 = plays.apply(p, c, GM)
    assert r1["status"] == "committed" and r2["replayed"] and r2["revision"] == r1["revision"] == 1
    assert plays.load(p)[1]["counter"] == 2                         # applied exactly once


def test_same_id_different_payload_or_initiator_refused(plays):
    p = new(plays)["id"]
    plays.apply(p, cmd("inc", 0, cid="cmd-00000002", by=1), GM)
    r = plays.apply(p, cmd("inc", 1, cid="cmd-00000002", by=9), GM)
    assert r["status"] == "rejected" and r["error"]["code"] == "command_id_reused"
    r = plays.apply(p, cmd("inc", 0, cid="cmd-00000002", by=1), Actor("player", "dev1"))
    assert r["error"]["code"] == "command_id_reused"
    info, state = plays.load(p)
    assert state["counter"] == 1 and info["revision"] == 1


def test_stale_revision_conflict_carries_current_state(plays):
    p = new(plays)["id"]
    plays.apply(p, cmd("inc", 0), GM)
    with pytest.raises(StaleRevision) as e:
        plays.apply(p, cmd("inc", 0), GM)
    assert e.value.revision == 1 and e.value.state["counter"] == 1
    assert plays.load(p)[0]["revision"] == 1


def test_rejection_recorded_and_side_effect_free(plays):
    p = new(plays)["id"]
    r = plays.apply(p, cmd("nope", 0, cid="cmd-00000003"), GM)
    assert r["status"] == "rejected" and r["revision"] == 0
    assert plays.apply(p, cmd("nope", 0, cid="cmd-00000003"), GM)["replayed"]
    assert plays.load(p)[0]["revision"] == 0


def test_concurrent_same_command_applied_once(plays):
    p = new(plays)["id"]
    c = cmd("inc", 0, cid="cmd-00000004", by=1)
    out, barrier = [], threading.Barrier(4)

    def go():
        barrier.wait()
        out.append(plays.apply(p, c, GM))
    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert plays.load(p)[1]["counter"] == 1
    assert sum(1 for r in out if not r.get("replayed")) == 1




def test_save_only_via_save_and_finish_and_exit_without_save(plays, published):
    p = new(plays)["id"]
    plays.apply(p, cmd("inc", 0, by=3), GM)
    assert plays.get_save(p) is None and plays.list_saves() == []    # no implicit / auto save
    s = plays.save_and_finish(p)
    assert s["summary"]["heroes"] == [{"name": "Аня", "class_id": "class.ranger", "alive": True, "class_name": None}]
    assert s["summary"]["campaign_name"] == "Башня" and "secret" not in json.dumps(s["summary"])
    assert plays.load(p)[0]["status"] == "finished"
    r = plays.apply(p, cmd("inc", 1), GM)
    assert r["error"]["code"] == "playthrough_finished"
    plays.resume(p)
    snap = plays.get_save(p)
    rev = plays.load(p)[0]["revision"]
    plays.apply(p, cmd("inc", rev, by=10), GM)                       # play on, then "exit without save"
    assert plays.get_save(p) == snap                                 # the resumable snapshot did not move
    with pytest.raises(Conflict) as e:
        plays.resume(p)                                              # unsaved progress needs explicit discard
    assert e.value.code == "unsaved_progress"
    res = plays.resume(p, discard_unsaved=True)
    assert res["state"]["counter"] == 3 and res["revision"] > rev + 1
    assert res["state"]["heroes"] == ["h0"]                          # same heroes, none created


def test_save_refused_during_pending_check_and_transition(plays):
    p = new(plays)["id"]
    plays.apply(p, cmd("check", 0), GM)
    with pytest.raises(Conflict) as e:
        plays.save_and_finish(p)
    assert e.value.code == "pending_check"
    assert plays.get_save(p) is None and plays.load(p)[0]["status"] == "active"
    plays.apply(p, cmd("resolve", 1), GM)
    plays.apply(p, cmd("transition", 2), GM)
    with pytest.raises(Conflict) as e:
        plays.save_and_finish(p)
    assert e.value.code == "transition_in_progress"


def test_save_failure_keeps_old_save(plays, published):
    p = new(plays)["id"]
    plays.apply(p, cmd("inc", 0, by=1), GM)
    plays.save_and_finish(p)
    old = plays.get_save(p)
    plays.resume(p)
    rev = plays.load(p)[0]["revision"]
    plays.apply(p, cmd("inc", rev, by=100), GM)

    def boom(session):
        raise OSError("disk full (injected)")
    event.listen(published.sm, "before_commit", boom)
    try:
        with pytest.raises(OSError):
            plays.save_and_finish(p)
    finally:
        event.remove(published.sm, "before_commit", boom)
    assert plays.get_save(p) == old                                  # the old snapshot is intact
    info, state = plays.load(p)
    assert info["status"] == "active" and state["counter"] == 101   # live state not lost either
    with published.sm() as db:
        assert db.query(PlaythroughSaveRow).count() == 1


def test_exactly_one_save_row_per_playthrough(plays, published):
    p = new(plays)["id"]
    for _ in range(3):
        plays.save_and_finish(p)
        plays.resume(p)
        rev = plays.load(p)[0]["revision"]
        plays.apply(p, cmd("inc", rev), GM)
    with published.sm() as db:
        assert db.query(PlaythroughSaveRow).filter_by(playthrough_id=p).count() == 1


def test_test_playthrough_never_saved_or_listed(plays):
    t = new(plays, test=True)["id"]
    with pytest.raises(Conflict) as e:
        plays.save_and_finish(t)
    assert e.value.code == "test_not_saved"
    assert t not in [x["id"] for x in plays.list()] and plays.list_saves() == []
    plays.discard_test(t)
    with pytest.raises(NotFound):
        plays.load(t)
    real = new(plays)["id"]
    with pytest.raises(Conflict):
        plays.discard_test(real)


def test_resume_without_save_refused(plays):
    p = new(plays)["id"]
    with pytest.raises(NotFound):
        plays.resume(p)


def test_mode_must_be_allowed(plays, published):
    from app.store.errors import Invalid

    with pytest.raises(Invalid):
        plays.create("camp.one", 1, "duel")
    with pytest.raises(NotFound):
        plays.create("camp.one", 9, "gm")


def test_live_state_and_save_are_different_rows(plays, published):
    p = new(plays)["id"]
    plays.apply(p, cmd("win", 0), GM)
    plays.save_and_finish(p)
    with published.sm() as db:
        live = db.get(PlaythroughRow, p)
        save = db.get(PlaythroughSaveRow, p)
        assert live.state_json == save.state_json and save.revision == live.revision
    from app.store.campaigns import Campaigns

    assert Campaigns(published).launch_catalog()[0]["completion"] == "completed"


def test_q20_registry_keeps_a_bounded_tail_and_a_late_duplicate_never_reapplies(plays, monkeypatch):
    """Q20: the idempotency registry is trimmed to the last COMMAND_TAIL revisions; a duplicate of a trimmed committed
    command is refused as stale (it cannot apply twice), a recent duplicate is still answered from the registry."""
    import app.store.playthroughs as mod
    from app.store.db import PlaythroughCommandRow
    from sqlalchemy import func, select

    monkeypatch.setattr(mod, "COMMAND_TAIL", 8)
    monkeypatch.setattr(mod, "COMMAND_PRUNE_EVERY", 4)
    p = new(plays)["id"]
    first = cmd("inc", 0, cid="cmd-first-0001", by=1)
    plays.apply(p, first, GM)
    for rev in range(1, 40):
        plays.apply(p, cmd("inc", rev, by=1), GM)
    recent = cmd("nope", 40, cid="cmd-recent-001")
    plays.apply(p, recent, GM)                                          # a rejection at the current revision
    with plays.store.sm() as db:
        rows = db.scalar(select(func.count()).select_from(PlaythroughCommandRow)
                         .where(PlaythroughCommandRow.playthrough_id == p))
    assert rows <= 8 + 4 + 1                                            # bounded, not 41
    with pytest.raises(StaleRevision):
        plays.apply(p, first, GM)                                       # trimmed + old revision: never applied twice
    assert plays.load(p)[1]["counter"] == 40
    assert plays.apply(p, recent, GM)["replayed"]                       # still in the tail



def test_c_srv_05_refusals_at_one_revision_are_bounded_and_a_payload_is_capped(plays, monkeypatch):
    """C-SRV-05: a phone spamming refused commands while the revision stands still (a pause, a finished game) keeps
    at most REJECTED_TAIL registry rows; the newest refusal is still answered from the registry; an oversized
    payload is refused before it reaches the store."""
    import app.store.playthroughs as mod
    from app.store.db import PlaythroughCommandRow
    from pydantic import ValidationError
    from sqlalchemy import func, select

    monkeypatch.setattr(mod, "REJECTED_TAIL", 5)
    p = new(plays)["id"]
    plays.apply(p, cmd("inc", 0, by=1), GM)
    for _ in range(40):
        assert plays.apply(p, cmd("nope", 1), GM)["status"] == "rejected"
    last = cmd("nope", 1, cid="cmd-last-refusal")
    plays.apply(p, last, GM)
    with plays.store.sm() as db:
        rows = db.scalar(select(func.count()).select_from(PlaythroughCommandRow)
                         .where(PlaythroughCommandRow.playthrough_id == p))
    assert rows == 1 + 5                                                # the commit + the newest five refusals
    assert plays.apply(p, last, GM)["replayed"]
    plays.save_and_finish(p)
    for _ in range(20):                                                 # a finished game refuses everything
        assert plays.apply(p, cmd("inc", 1, by=1), GM)["error"]["code"] == "playthrough_finished"
    with plays.store.sm() as db:
        rows = db.scalar(select(func.count()).select_from(PlaythroughCommandRow)
                         .where(PlaythroughCommandRow.playthrough_id == p))
    assert rows <= 1 + 5
    with pytest.raises(ValidationError):
        cmd("inc", 1, blob="x" * (mod.PAYLOAD_MAX_BYTES + 1))



def test_c_srv_10_startup_tidy_drops_only_what_nothing_can_use(plays):
    """C-SRV-10: used/expired codes, revoked devices of closed games, long-abandoned never-saved playthroughs and
    never-started lobbies, and old projector-table records go; a save, its playthrough, a started game and a
    recent lobby stay."""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import func, select

    from app.play import db as play_db
    from app.play.db import DeviceRow, InviteRow, LobbyRow
    from app.play.housekeeping import tidy_on_startup
    from app.storage.db import Base as TableBase, CommandRow
    from app.store.db import PlaythroughRow

    store = plays.store
    play_db.create_all(store.engine)
    TableBase.metadata.create_all(store.engine)
    now = datetime.now(timezone.utc)
    old, fresh = (now - timedelta(days=40)).isoformat(timespec="milliseconds"), now.isoformat(timespec="milliseconds")
    saved, abandoned, recent, lobby_old, lobby_new = (new(plays)["id"] for _ in range(5))
    plays.save_and_finish(saved)
    plays.exit_unsaved(abandoned)
    plays.exit_unsaved(recent)
    with store.sm() as db:
        for pid in (saved, abandoned, lobby_old):
            db.get(PlaythroughRow, pid).updated_at = old
        db.add(LobbyRow(playthrough_id=lobby_old, settings_json="{}", status="open", revision=0, created_at=old, updated_at=old))
        db.add(LobbyRow(playthrough_id=lobby_new, settings_json="{}", status="open", revision=0, created_at=fresh, updated_at=fresh))
        db.add(InviteRow(code_hash="used", playthrough_id=lobby_new, role="hero", expires_at=fresh, used=1))
        db.add(InviteRow(code_hash="expired", playthrough_id=lobby_new, role="hero",
                         expires_at=(now - timedelta(minutes=5)).isoformat(timespec="seconds"), used=0))
        db.add(InviteRow(code_hash="live", playthrough_id=lobby_new, role="hero",
                         expires_at=(now + timedelta(minutes=5)).isoformat(timespec="seconds"), used=0))
        db.add(DeviceRow(id="dev-gone", playthrough_id=saved, role="hero", name="t", token_hash="a", created_at=old, revoked=1))
        db.add(DeviceRow(id="dev-keep", playthrough_id=saved, role="hero", name="t", token_hash="b", created_at=old, revoked=0))
        db.add(DeviceRow(id="dev-live", playthrough_id=lobby_new, role="hero", name="t", token_hash="c", created_at=fresh, revoked=1))
        db.add(CommandRow(session_id="table", command_id="old", type="x", revision=1, result_json="{}", created_at=old,
                          payload_hash="h", initiator="gm"))
        db.add(CommandRow(session_id="table", command_id="new", type="x", revision=2, result_json="{}", created_at=fresh,
                          payload_hash="h", initiator="gm"))
        db.commit()
    out = tidy_on_startup(store, now)
    assert out == {"invites": 2, "devices": 1, "playthroughs": 2, "table_commands": 1}
    with store.sm() as db:
        ids = set(db.scalars(select(PlaythroughRow.id)))
        assert ids == {saved, recent, lobby_new}                 # the save, a fresh exit, a fresh lobby
        assert set(db.scalars(select(InviteRow.code_hash))) == {"live"}
        assert set(db.scalars(select(DeviceRow.id))) == {"dev-keep", "dev-live"}
        assert db.scalar(select(func.count()).select_from(CommandRow)) == 1
    assert [s["playthrough_id"] for s in plays.list_saves()] == [saved]
    assert tidy_on_startup(store, now) == {"invites": 0, "devices": 0, "playthroughs": 0, "table_commands": 0}
