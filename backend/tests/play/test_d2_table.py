"""D2 (independent audit D2-03..05, D1/D2-04): the physical-table block of every view.

b6ba843 kept the figures mode and the placement confirmation in ONE browser's localStorage: a new browser, the
table window on another computer or a cleared storage drew digital heroes over the physical ones, and a
confirmation stayed attached to a scene id for ever (after save + resume onto the same map, nothing asked to
place the figures again). Now the server carries `view.table` to every role, the public one included."""

import json

import pytest

from app.store.campaigns import Campaigns
from tests.play.conftest import P

wf = pytest.importorskip("game.world_factory")


def _display_view(env, pid):
    ws = env.pc.websocket_connect(f"/ws/v2/playthroughs/{pid}")
    s = ws.__enter__()
    try:
        s.send_json({"type": "auth", "token": None, "as": "display"})
        while True:
            m = s.receive_json()
            if m["type"] == "view":
                return m["view"]
    finally:
        ws.__exit__(None, None, None)


def test_figures_mode_reaches_every_screen_from_the_lobby(env):
    pid, devs = env.group("no_gm", heroes=1, figures="physical")
    env.start(pid)
    (h1, _, _), = devs
    pc = env.pc.get(f"{P}/{pid}/view").json()["view"]["table"]
    phone = env.lan.get(f"{P}/{pid}/view", headers=h1).json()["view"]["table"]
    public = _display_view(env, pid)["table"]
    for t in (pc, phone, public):
        assert t["figures"] == "physical"
        assert set(t) == {"figures", "entry", "place_seq", "ready"}      # nothing else: no secrets in the block
    assert pc["entry"] == phone["entry"] == public["entry"]
    other, _ = env.group("no_gm", heroes=1)                              # the default stays drawn figures
    env.start(other)
    assert env.pc.get(f"{P}/{other}/view").json()["view"]["table"]["figures"] == "virtual"


def _two_scenes(env, figures="physical"):
    cv = json.loads(wf.make_world([wf.scene("s1"), wf.scene("s2")], transitions=[
        {"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"},
        {"id": "t2", "from_scene": "s2", "from_point": "out", "to_scene": "s1", "to_point": "in"}]).model_dump_json())
    with env.svc.store.sm() as db:
        Campaigns(env.svc.store).store_version(db, cv)
        db.commit()
    pid = env.lobby("no_gm", cid="camp.world", hero_count=1, figures=figures)
    h, _, _ = env.device(pid)
    env.seat(pid, h, "h1")
    env.start(pid)
    return pid, h


def _travel(env, pid, h, scene, transition):
    """A real transition through the engine (the hero stands on the exit point first)."""
    def place(st):
        st["characters"]["h1"]["pos"].update({"scene": scene, "x": 9, "y": 2})
        st["turn"].update({"side": "heroes", "active": "h1", "acted": False})
    env.write_state(pid, place)
    r = env.cmd(env.lan, pid, "travel", headers=h, hero="h1", transition=transition)
    assert r.json()["status"] == "committed", r.text
    st = env.state(pid)
    if st.get("pause"):         # a narrative/transition pause: the computer continues
        env.cmd(env.pc, pid, "continue")
    assert env.state(pid)["scene"] != scene


def test_placement_repeat_and_ready_belong_to_the_current_entry(env):
    pid, h1 = _two_scenes(env)
    t0 = env.pc.get(f"{P}/{pid}/view").json()["view"]["table"]
    rev0 = env.pc.get(f"{P}/{pid}/view").json()["revision"]
    assert t0["ready"] is False and t0["place_seq"] == 0
    # a phone (or anything over the LAN) never drives the table
    assert env.lan.post(f"{P}/{pid}/table", headers=h1, json={"action": "place_ready"}).status_code in (401, 403)
    r = env.pc.post(f"{P}/{pid}/table", json={"action": "place_again"})
    assert r.status_code == 200 and r.json()["view"]["table"]["place_seq"] == 1
    assert env.pc.post(f"{P}/{pid}/table", json={"action": "nonsense"}).status_code == 422
    r = env.pc.post(f"{P}/{pid}/table", json={"action": "place_ready"})
    assert r.json()["view"]["table"]["ready"] is True
    assert r.json()["revision"] == rev0                                 # presentation only: no game revision

    # another map: a new entry, the confirmation does not carry over
    assert env.pc.get(f"{P}/{pid}/view").json()["view"]["scene"]["id"] == "s1"
    _travel(env, pid, h1, "s1", "t1")
    t1 = env.pc.get(f"{P}/{pid}/view").json()["view"]["table"]
    assert t1["entry"] != t0["entry"] and t1["ready"] is False
    env.pc.post(f"{P}/{pid}/table", json={"action": "place_ready"})
    # back to the first map (A -> B -> A): again a new entry, place again
    _travel(env, pid, h1, "s2", "t2")
    t2 = env.pc.get(f"{P}/{pid}/view").json()["view"]["table"]
    assert t2["entry"] not in (t0["entry"], t1["entry"]) and t2["ready"] is False


def test_resume_on_the_same_map_asks_to_place_the_figures_again(env):
    pid, devs = env.group("no_gm", heroes=1, figures="physical")
    env.start(pid)
    env.pc.post(f"{P}/{pid}/table", json={"action": "place_ready"})
    before = env.pc.get(f"{P}/{pid}/view").json()
    assert before["view"]["table"]["ready"] is True
    saved = env.pc.post(f"{P}/{pid}/save-and-finish", json={"expected_revision": before["revision"]})
    assert saved.status_code == 200, saved.text
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    after = env.pc.get(f"{P}/{pid}/view").json()["view"]
    assert after["scene"]["id"] == before["view"]["scene"]["id"]        # the same map...
    assert after["table"]["entry"] != before["view"]["table"]["entry"]   # ...but a new entry onto it
    assert after["table"]["ready"] is False


def test_editor_test_playthrough_has_drawn_figures_and_no_table_control(env):
    r = env.pc.post(f"{P}/test", json={"campaign_id": "camp.test", "version": 1})
    if r.status_code != 201:
        pytest.skip(f"debug route unavailable here: {r.status_code}")
    pid = r.json()["id"]
    assert r.json()["view"]["table"]["figures"] == "virtual"
    assert env.pc.post(f"{P}/{pid}/table", json={"action": "place_ready"}).status_code == 403


def test_voice_choice_is_the_games_own_setting(env):
    """C-FTS-07: «озвучка / только текст» is stored with the game and reaches every screen (a new browser, the
    table window), not only the browser that made the lobby; unset = no override (the campaign default)."""
    pid, devs = env.group("no_gm", heroes=1, voice="text")
    env.start(pid)
    assert env.pc.get(f"{P}/{pid}/view").json()["view"]["table"]["voice"] == "text"
    h1 = devs[0][0]
    assert env.lan.get(f"{P}/{pid}/view", headers=h1).json()["view"]["table"]["voice"] == "text"
    pid2, _ = env.group("no_gm", heroes=1)
    env.start(pid2)
    assert "voice" not in env.pc.get(f"{P}/{pid2}/view").json()["view"]["table"]
