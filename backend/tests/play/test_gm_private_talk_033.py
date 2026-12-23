"""0.3.3 S2: a private talk of a hero whose phone is gone. In a game with a Game Master the hero nobody takes is played
at the computer, and the talk its phone had opened must not hold the whole party for ever."""

from __future__ import annotations

from .conftest import P
from .test_party_safety_033 import code, ok, world


def private_talk(env, mode="gm"):
    """h1 talks to the keeper in private from its phone, then the evening is saved."""
    world(env)
    pid = env.lobby(mode, cid="camp.world", hero_count=2)
    phones = []
    for i in range(2):
        h, _, _ = env.device(pid)
        env.seat(pid, h, f"h{i + 1}")
        phones.append(h)
    env.start(pid)

    def beside(st):
        st["characters"]["h1"]["pos"].update(x=1, y=2)
        st["characters"]["h2"]["pos"].update(x=1, y=4)
        st["turn"].update(side="heroes", active="h1", acted=False, movement_left=3)
    env.write_state(pid, beside)
    ok(env.cmd(env.lan, pid, "dialogue_start", headers=phones[0], hero="h1", npc="s1.keeper", private=True))
    s = env.state(pid)["world"]["dialogue"]["active"]
    assert s["private"]
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    return pid, phones, s


def test_the_game_master_ends_the_private_talk_of_a_hero_played_at_the_computer(env):
    pid, _, s = private_talk(env)
    assert env.pc.post(f"{P}/{pid}/control", json={"control": "phones", "again": True}).status_code == 200
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert env.state(pid)["characters"]["h1"]["controller"] == "pc"
    assert code(env.cmd(env.pc, pid, "end_turn", hero="h1")) == "dialogue_active"     # the talk holds the turn …
    ok(env.cmd(env.pc, pid, "dialogue_leave", session=s["id"]))                        # … and the computer can end it
    ok(env.cmd(env.pc, pid, "end_turn", hero="h1"))


def test_the_game_master_still_does_not_touch_the_private_talk_of_a_phone(env):
    pid, _, s = private_talk(env)
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert env.state(pid)["characters"]["h1"]["controller"].startswith("device:")
    assert code(env.cmd(env.pc, pid, "dialogue_leave", session=s["id"])) == "forbidden"
    assert code(env.cmd(env.pc, pid, "dialogue_choose", session=s["id"], step=s["step"], option="take")) == "forbidden"
