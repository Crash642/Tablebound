"""QA red team: the single save, resume, exit without saving, editor-test isolation (master task §6.4, §5.4;
ADR-0013 §5-6; acceptance U05, U11)."""

from __future__ import annotations

from fastapi.testclient import TestClient

import pytest

from app.api.play import service_for
from app.main import create_app
from app.services.lan import mark_lan

from .conftest import P, LoopbackClient


def _rev(env, pid):
    return env.pc.get(f"{P}/{pid}/view").json()["revision"]


def test_no_autosave_single_save_finish_and_resume_same_state(env):
    pid, devs = env.group("no_gm", heroes=2)
    env.start(pid)
    (h1, _, _), (h2, _, _) = devs
    assert env.cmd(env.lan, pid, "end_turn", headers=h1, hero="h1").json()["status"] == "committed"
    assert env.svc.plays.get_save(pid) is None              # commands never write the resumable snapshot
    assert env.pc.get("/api/v2/saves").json() == []
    live = env.state(pid)
    r = env.pc.post(f"{P}/{pid}/save-and-finish", json={"expected_revision": _rev(env, pid)})
    assert r.status_code == 200, r.text
    saved = env.svc.plays.get_save(pid)
    assert saved["state"] == live and len(env.pc.get("/api/v2/saves").json()) == 1
    # finished: nothing more is applied, by anybody
    r = env.cmd(env.lan, pid, "end_turn", headers=h2, hero="h2")
    assert r.json()["status"] == "rejected" and r.json()["error"]["code"] == "playthrough_finished"
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 409
    # resume: the very same state, a newer revision, same tokens keep working
    rev_before = _rev(env, pid)
    r = env.pc.post(f"{P}/{pid}/resume", json={})
    assert r.status_code == 200, r.text
    assert env.state(pid) == live and _rev(env, pid) > rev_before
    assert env.cmd(env.lan, pid, "end_turn", headers=h2, hero="h2").json()["status"] == "committed"
    # a second save replaces the first: still exactly one row
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    assert len(env.pc.get("/api/v2/saves").json()) == 1


def test_resume_with_unsaved_progress_needs_discard_and_restores_the_save(env):
    pid, devs = env.group("no_gm", heroes=2)
    env.start(pid)
    (h1, _, _), (h2, _, _) = devs
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    saved = env.svc.plays.get_save(pid)["state"]
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert env.cmd(env.lan, pid, "end_turn", headers=h1, hero="h1").json()["status"] == "committed"
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 409           # unsaved_progress
    assert env.pc.post(f"{P}/{pid}/resume", json={"discard_unsaved": True}).status_code == 200
    assert env.state(pid) == saved
    assert env.svc.plays.get_save(pid)["state"] == saved


def test_two_playthroughs_are_independent(env):
    a, da = env.group("no_gm", heroes=1)
    b, db_ = env.group("no_gm", heroes=1)
    env.start(a)
    env.start(b)
    sb = env.state(b)
    assert env.cmd(env.lan, a, "end_turn", headers=da[0][0], hero="h1").json()["status"] == "committed"
    assert env.pc.post(f"{P}/{a}/save-and-finish", json={}).status_code == 200
    assert env.state(b) == sb and env.svc.plays.get_save(b) is None
    # a's token cannot touch b
    assert env.cmd(env.lan, b, "end_turn", headers=da[0][0], hero="h1").status_code == 403


def test_editor_test_is_never_saved_listed_or_reachable_by_devices(env):
    pid_g, devs = env.group("gm", heroes=1)
    r = env.pc.post(f"{P}/test", json={"campaign_id": "camp.test", "version": 1})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    assert env.pc.post(f"{P}/{tid}/save-and-finish", json={}).status_code == 409
    assert tid not in [p["id"] for p in env.pc.get("/api/v2/playthroughs").json()]
    assert env.lan.get(f"{P}/{tid}/view", headers=devs[0][0]).status_code == 403
    assert env.pc.post(f"{P}/{tid}/invitations", json={"role": "hero"}).status_code == 403
    # debug commands exist only here
    assert env.cmd(env.pc, tid, "debug_set_hp", character="t1", hp=1).json()["status"] == "committed"
    env.start(pid_g)
    r = env.cmd(env.pc, pid_g, "debug_set_hp", character="h1", hp=0)
    assert r.json()["status"] == "rejected" and r.json()["error"]["code"] == "forbidden"
    assert env.pc.delete(f"{P}/test/{tid}").status_code == 200
    assert env.pc.get(f"{P}/{tid}/view").status_code == 404


# ---------------------------------------------------------------------------------------------- defects

# QA-002a: fixed by the integrator (Playthroughs.exit_unsaved); kept as a regression guard.
def test_qa002a_exit_without_save_stops_the_live_game(env):
    pid, devs = env.group("no_gm", heroes=2)
    env.start(pid)
    (h1, _, _), (h2, _, _) = devs
    assert env.cmd(env.lan, pid, "end_turn", headers=h1, hero="h1").json()["status"] == "committed"
    r = env.pc.post(f"{P}/{pid}/exit")
    assert r.status_code == 200 and r.json()["saved"] is False
    r = env.cmd(env.lan, pid, "end_turn", headers=h2, hero="h2")
    assert r.status_code != 200 or r.json()["status"] == "rejected", r.text


def test_qa002_first_unsaved_game_has_no_resumable_progress_after_restart(tmp_path):
    from .conftest import publish
    data = tmp_path / "data"
    app1 = create_app(data)
    with LoopbackClient(app1) as pc, TestClient(mark_lan(app1)) as lan:
        svc = service_for(data)
        publish(svc)
        pid = pc.post(f"{P}/lobbies", json={"campaign_id": "camp.test", "version": 1, "mode": "no_gm"}).json()[
            "playthrough_id"]
        code = pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).json()["code"]
        tok = lan.post(f"{P}/pair", json={"code": code, "name": "A"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        from .conftest import factory
        lan.post(f"{P}/{pid}/seats/h1/claim", headers=h)
        lan.put(f"{P}/{pid}/seats/h1/hero", headers=h, json={"class_id": "cls.fighter", "name": "A",
                                                             "base_stats": dict(factory.STATS_OK)})
        lan.post(f"{P}/{pid}/seats/h1/ready", headers=h, json={"ready": True})
        assert pc.post(f"{P}/{pid}/start").status_code == 200
        rev = pc.get(f"{P}/{pid}/view").json()["revision"]
        r = lan.post(f"{P}/{pid}/commands", headers=h, json={"command_id": "qa-cmd-0001", "type": "end_turn",
                                                              "expected_revision": rev, "payload": {"hero": "h1"}})
        assert r.json()["status"] == "committed"
    # "power loss": a new app on the same folder, no save was ever made
    app2 = create_app(data)
    with LoopbackClient(app2) as pc, TestClient(mark_lan(app2)) as lan:
        rev2 = pc.get(f"{P}/{pid}/view").json()["revision"]
        r = lan.post(f"{P}/{pid}/commands", headers=h, json={"command_id": "qa-cmd-0002", "type": "end_turn",
                                                              "expected_revision": rev2, "payload": {"hero": "h1"}})
        assert r.status_code != 200 or r.json()["status"] == "rejected", (rev2, r.text)


def test_qa003_unstarted_lobby_cannot_be_saved(env):
    pid = env.lobby("no_gm", hero_count=2)
    r = env.pc.post(f"{P}/{pid}/save-and-finish", json={})
    assert r.status_code == 409, r.text
    assert env.pc.get("/api/v2/saves").json() == []


def test_qa004_hidden_test_version_is_not_playable_as_real_game(env):
    r = env.pc.post("/api/v2/playthroughs/test-from-draft", json={"campaign_id": "key_and_door"})
    assert r.status_code == 201, r.text
    v = r.json()["test_version"]
    hidden = "__test__.key_and_door"
    r1 = env.pc.post(f"{P}/lobbies", json={"campaign_id": hidden, "version": v, "mode": "solo"})
    r2 = env.pc.post("/api/v2/playthroughs", json={"campaign_id": hidden, "version": v, "mode": "solo"})
    assert r1.status_code >= 400 and r2.status_code >= 400, (r1.status_code, r2.status_code)


def test_editor_test_prefixes_cover_the_test_path_and_the_retired_one():
    """Q21: one editor-test path (hidden stored versions); the retired in-memory prefix stays refused for a normal
    playthrough so an old id can never be played as a real game."""
    from app.store.campaigns import TEST_VERSION_PREFIX
    from app.store.playthroughs import EDITOR_TEST_PREFIXES
    assert set(EDITOR_TEST_PREFIXES) == {TEST_VERSION_PREFIX, "~test~"}
    import app.play.testplay as tp
    assert not hasattr(tp, "TEST_PREFIX") and not hasattr(tp.PlayStore, "test_versions")


def test_qa008_editor_test_rows_do_not_survive_restart(tmp_path):
    from .conftest import publish
    data = tmp_path / "data"
    app1 = create_app(data)
    with LoopbackClient(app1) as pc:
        publish(service_for(data))
        tid = pc.post(f"{P}/test", json={"campaign_id": "camp.test", "version": 1}).json()["id"]
    app2 = create_app(data)
    with LoopbackClient(app2) as pc:
        ids = [p["id"] for p in pc.get("/api/v2/playthroughs?include_test=true").json()]
        assert tid not in ids


def test_restart_keeps_open_lobbies_and_saved_games_resume_from_their_save(tmp_path):
    """QA-002b fix guard: the startup clean-up closes only started, unsaved progress; an open lobby stays open,
    a saved-and-resumed game goes back to its save (resumable again), hidden test-from-draft versions go away."""
    from app.store.campaigns import TEST_VERSION_PREFIX
    from app.store.db import CampaignVersionRow
    from sqlalchemy import select

    from .conftest import Env, publish
    data = tmp_path / "data"
    app1 = create_app(data)
    with LoopbackClient(app1) as pc, TestClient(mark_lan(app1)) as lan:
        env = Env(app1, pc, lan)
        env.svc = service_for(data)
        publish(env.svc)
        lobby = env.lobby("no_gm", hero_count=1)
        pid, devs = env.group("no_gm", heroes=1)
        env.start(pid)
        h1 = devs[0][0]
        assert env.cmd(lan, pid, "end_turn", headers=h1, hero="h1").json()["status"] == "committed"
        assert pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
        saved = env.svc.plays.get_save(pid)["state"]
        assert pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
        assert env.cmd(lan, pid, "end_turn", headers=h1, hero="h1").json()["status"] == "committed"
        assert pc.post("/api/v2/playthroughs/test-from-draft", json={"campaign_id": "key_and_door"}).status_code == 201
    app2 = create_app(data)
    with LoopbackClient(app2) as pc:
        svc = service_for(data)
        info, st = svc.plays.load(lobby)
        assert info["status"] == "active" and st.get("started") is False      # the open lobby is untouched
        assert pc.get(f"{P}/{lobby}/lobby").status_code == 200
        info, st = svc.plays.load(pid)
        assert info["status"] == "exited" and st == saved                     # unsaved progress dropped
        assert [s["playthrough_id"] for s in pc.get("/api/v2/saves").json()] == [pid]
        assert pc.post(f"{P}/{pid}/resume", json={}).status_code == 200      # continue from the save
        with svc.store.sm() as db:
            assert db.scalars(select(CampaignVersionRow).where(
                CampaignVersionRow.campaign_id.startswith(TEST_VERSION_PREFIX))).all() == []
